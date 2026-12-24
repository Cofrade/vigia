"""Hace una petición y dice si el servicio está bien, cuánto tardó y, si no, por qué."""

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from vigia.config import Monitor

MAX_CUERPO = 256 * 1024


@dataclass(frozen=True)
class Resultado:
    fecha: datetime
    latencia_ms: int | None = None
    motivo: str | None = None

    @property
    def ok(self) -> bool:
        return self.motivo is None


def crear_cliente(concurrentes: int) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"user-agent": "vigia/0.1"},
        # Cada chequeo abre su conexión, como haría alguien que llega de nuevas: así se
        # nota si falla el DNS o el certificado.
        limits=httpx.Limits(max_connections=concurrentes, max_keepalive_connections=0),
        timeout=None,  # el tope lo pone asyncio.timeout, más abajo
    )


async def comprobar(cliente: httpx.AsyncClient, m: Monitor) -> Resultado:
    fecha = datetime.now(UTC)
    inicio = time.perf_counter()
    try:
        # Los tiempos de httpx son por operación: un servidor que mande un byte de vez en
        # cuando no los agotaría nunca. Este tope es para la petición entera.
        async with asyncio.timeout(m.tiempo_max), cliente.stream("GET", m.url) as respuesta:
            cuerpo = await _leer(respuesta)
    except TimeoutError:
        return Resultado(fecha, motivo=f"Sin respuesta en {m.tiempo_max:g} s")
    except httpx.ConnectError as error:
        certificado = "CERTIFICATE" in str(error).upper()
        return Resultado(
            fecha, motivo="Certificado no válido" if certificado else "No se puede conectar"
        )
    except httpx.HTTPError as error:
        return Resultado(fecha, motivo=f"Respuesta cortada ({type(error).__name__})")

    latencia = round((time.perf_counter() - inicio) * 1000)
    if motivo := _que_falla(m, respuesta.status_code, cuerpo):
        # Sin latencia: un error 503 instantáneo haría que el P95 pareciera mejor.
        return Resultado(fecha, motivo=motivo)
    if m.lento and latencia > m.lento:
        return Resultado(fecha, latencia, f"Lento: {latencia} ms, el máximo es {m.lento}")
    return Resultado(fecha, latencia)


async def _leer(respuesta: httpx.Response) -> str:
    """Lee la respuesta con un tope, por si alguien apunta a una descarga enorme."""
    cuerpo = b""
    async for trozo in respuesta.aiter_bytes():
        cuerpo += trozo
        if len(cuerpo) >= MAX_CUERPO:
            break
    return cuerpo[:MAX_CUERPO].decode("utf-8", errors="replace")


def _que_falla(m: Monitor, codigo: int, cuerpo: str) -> str | None:
    if codigo != m.codigo:
        return f"Código {codigo} en vez de {m.codigo}"
    if m.contiene and m.contiene not in cuerpo:
        return f"Falta «{m.contiene}» en la respuesta"
    return None
