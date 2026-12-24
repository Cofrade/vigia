import asyncio
import os
from contextlib import asynccontextmanager

import asyncpg
import pytest

from vigia import db
from vigia.config import Config, Monitor

URL_DB = os.environ.get("DATABASE_URL_TEST", "postgresql://vigia:vigia@127.0.0.1:5434/vigia_test")


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def pool():
    """Una base vacía para cada prueba."""
    async with asyncpg.create_pool(URL_DB, min_size=2, max_size=10) as pool:
        await pool.execute("DROP TABLE IF EXISTS avisos, caidas, chequeos, monitores")
        yield pool


@pytest.fixture
async def api_config(pool) -> Config:
    config = Config((Monitor("api", "http://ejemplo.test", fallos=2),), webhook="http://x.test")
    await db.preparar(pool, config)
    return config


class Servidor:
    """Un servidor HTTP de verdad que se porta como diga cada prueba."""

    def __init__(self):
        self.recibido: list[tuple[dict, bytes]] = []
        self.codigo = 200
        self.cuerpo = b"todo bien"
        self.tarda = 0.0
        self.gota_a_gota = False
        self.a_la_vez = self.maximo_a_la_vez = 0
        self.url = ""

    async def atender(self, lector: asyncio.StreamReader, escritor: asyncio.StreamWriter):
        self.a_la_vez += 1
        self.maximo_a_la_vez = max(self.maximo_a_la_vez, self.a_la_vez)
        try:
            cabecera = (await lector.readuntil(b"\r\n\r\n")).decode()
            campos = dict(
                linea.lower().split(": ", 1) for linea in cabecera.split("\r\n")[1:] if linea
            )
            cuerpo = await lector.readexactly(int(campos.get("content-length", 0)))
            self.recibido.append((campos, cuerpo))
            await asyncio.sleep(self.tarda)
            escritor.write(
                f"HTTP/1.1 {self.codigo} X\r\ncontent-length: {len(self.cuerpo)}\r\n"
                "connection: close\r\n\r\n".encode()
            )
            for byte in self.cuerpo if self.gota_a_gota else [self.cuerpo]:
                escritor.write(bytes([byte]) if self.gota_a_gota else byte)
                await escritor.drain()
                await asyncio.sleep(0.05 if self.gota_a_gota else 0)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self.a_la_vez -= 1
            escritor.close()


@asynccontextmanager
async def levantar():
    servidor = Servidor()
    oyente = await asyncio.start_server(servidor.atender, "127.0.0.1", 0)
    servidor.url = f"http://127.0.0.1:{oyente.sockets[0].getsockname()[1]}/"
    try:
        yield servidor
    finally:
        oyente.close()


@pytest.fixture
async def servidor():
    async with levantar() as s:
        yield s
