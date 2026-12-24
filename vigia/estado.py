"""Convierte chequeos sueltos en caídas y recuperaciones."""

import asyncpg

from vigia.comprobador import Resultado
from vigia.config import Monitor


async def registrar(pool: asyncpg.Pool, m: Monitor, r: Resultado, avisar: bool) -> None:
    """Guarda el chequeo y, si cambia el estado, la caída y su aviso.

    Todo va en una transacción: o queda guardado entero o no queda nada. Por eso no puede
    haber una caída sin su aviso.
    """
    async with pool.acquire() as con, con.transaction():
        # FOR UPDATE: si llegan dos resultados del mismo monitor, el segundo espera.
        monitor = await con.fetchrow(
            "SELECT id, fallos_seguidos, fallando_desde FROM monitores "
            "WHERE nombre = $1 FOR UPDATE",
            m.nombre,
        )
        await con.execute(
            "INSERT INTO chequeos (monitor_id, fecha, ok, latencia_ms, motivo) "
            "VALUES ($1, $2, $3, $4, $5)",
            monitor["id"], r.fecha, r.ok, r.latencia_ms, r.motivo,
        )  # fmt: skip

        if r.ok:
            caida = await _recuperar(con, monitor["id"], r)
            tipo = "recuperacion"
        else:
            caida = await _fallar(con, monitor, m, r)
            tipo = "caida"

        if caida and avisar:
            await con.execute("INSERT INTO avisos (caida_id, tipo) VALUES ($1, $2)", caida, tipo)


async def _recuperar(con: asyncpg.Connection, monitor_id: int, r: Resultado) -> int | None:
    await con.execute(
        "UPDATE monitores SET fallos_seguidos = 0, fallando_desde = NULL WHERE id = $1", monitor_id
    )
    return await con.fetchval(
        "UPDATE caidas SET fin = $2 WHERE monitor_id = $1 AND fin IS NULL RETURNING id",
        monitor_id, r.fecha,
    )  # fmt: skip


async def _fallar(
    con: asyncpg.Connection, monitor: asyncpg.Record, m: Monitor, r: Resultado
) -> int | None:
    seguidos = monitor["fallos_seguidos"] + 1
    # La caída empezó con el primer fallo de la racha, no cuando se confirma.
    desde = monitor["fallando_desde"] or r.fecha
    await con.execute(
        "UPDATE monitores SET fallos_seguidos = $2, fallando_desde = $3 WHERE id = $1",
        monitor["id"], seguidos, desde,
    )  # fmt: skip
    if seguidos < m.fallos:
        return None  # un fallo suelto puede ser un parpadeo de la red
    return await con.fetchval(
        "INSERT INTO caidas (monitor_id, inicio, motivo) VALUES ($1, $2, $3) "
        "ON CONFLICT DO NOTHING RETURNING id",
        monitor["id"], desde, r.motivo,
    )  # fmt: skip
