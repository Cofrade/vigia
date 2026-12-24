"""Las tareas que trabajan de fondo.

    planificar ──> cola ──> trabajar (varias a la vez) ──> base de datos ──> avisar

La cola tiene un tamaño máximo y el planificador solo saca de la base lo que cabe. Si los
servicios tardan, los chequeos se retrasan en vez de amontonarse en memoria.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta

import asyncpg
import httpx

from vigia import avisos, estado
from vigia.comprobador import comprobar, crear_cliente
from vigia.config import Config

log = logging.getLogger("vigia")

TRABAJADORES = 20


class Motor:
    def __init__(self, pool: asyncpg.Pool, config: Config, secreto: str | None = None):
        self.pool = pool
        self.config = config
        self.secreto = secreto
        self.monitores = {m.nombre: m for m in config.monitores}
        self.cola: asyncio.Queue[str] = asyncio.Queue(maxsize=TRABAJADORES * 2)
        self.ultimo_latido = time.monotonic()

    @property
    def vivo(self) -> bool:
        """¿Quién vigila al vigía? /salud falla si el planificador lleva 15 s parado."""
        return time.monotonic() - self.ultimo_latido < 15

    async def correr(self) -> None:
        async with crear_cliente(TRABAJADORES + 1) as cliente, asyncio.TaskGroup() as tareas:
            tareas.create_task(self._repetir(self.planificar, cada=0.5))
            tareas.create_task(self._repetir(self.purgar, cada=3600))
            for _ in range(TRABAJADORES):
                tareas.create_task(self._repetir(lambda: self.trabajar(cliente)))
            if self.config.webhook:
                tareas.create_task(self._repetir(lambda: self.avisar(cliente), cada=1))

    async def _repetir(self, paso: Callable[[], Awaitable[None]], cada: float = 0) -> None:
        """Repite un paso para siempre. Un error se apunta y no tumba las demás tareas."""
        while True:
            try:
                await paso()
                await asyncio.sleep(cada)
            except Exception:
                log.exception("Ha fallado una tarea de fondo; se reintenta en 2 s")
                await asyncio.sleep(2)

    async def planificar(self) -> None:
        huecos = self.cola.maxsize - self.cola.qsize()
        for nombre in await self.tomar_pendientes(huecos):
            self.cola.put_nowait(nombre)
        self.ultimo_latido = time.monotonic()

    async def tomar_pendientes(self, cuantos: int) -> list[str]:
        # SKIP LOCKED: con varias copias en marcha, cada una toma monitores distintos y
        # ninguno se comprueba dos veces.
        filas = await self.pool.fetch(
            """
            UPDATE monitores
            SET proximo = CASE WHEN proximo + cada > now() THEN proximo + cada
                               ELSE now() + cada END
            WHERE id IN (
                SELECT id FROM monitores
                WHERE activo AND proximo <= now() AND nombre = ANY ($2::text[])
                ORDER BY proximo LIMIT $1
                FOR UPDATE SKIP LOCKED
            )
            RETURNING nombre
            """,
            cuantos, list(self.monitores),
        )  # fmt: skip
        return [f["nombre"] for f in filas]

    async def trabajar(self, cliente: httpx.AsyncClient) -> None:
        monitor = self.monitores[await self.cola.get()]
        resultado = await comprobar(cliente, monitor)
        await estado.registrar(self.pool, monitor, resultado, avisar=bool(self.config.webhook))
        if not resultado.ok:
            log.warning("%s: %s", monitor.nombre, resultado.motivo)

    async def avisar(self, cliente: httpx.AsyncClient) -> None:
        while await avisos.enviar_siguiente(self.pool, cliente, self.config.webhook, self.secreto):
            pass

    async def purgar(self) -> None:
        await self.pool.execute(
            "DELETE FROM chequeos WHERE fecha < now() - $1::interval",
            timedelta(days=self.config.guardar_dias),
        )
