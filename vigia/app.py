import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import asyncpg
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

from vigia import config, consultas, db, semilla
from vigia.motor import Motor

PANEL = Path(__file__).parent.parent / "panel" / "dist"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def ciclo(app: FastAPI):
    archivo = Path(os.environ.get("VIGIA_CONFIG", "vigia.toml"))
    ajustes = config.leer(archivo, os.environ.get("WEBHOOK_URL"))
    async with asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=2, max_size=10) as pool:
        await db.preparar(pool, ajustes)
        if os.environ.get("DEMO") == "true":
            await semilla.cargar(pool)
        app.state.pool = pool
        app.state.motor = Motor(pool, ajustes, os.environ.get("WEBHOOK_SECRETO"))
        tarea = asyncio.create_task(app.state.motor.correr())
        yield
        tarea.cancel()
        with suppress(asyncio.CancelledError):
            await tarea


app = FastAPI(title="Vigía", description="Monitor de APIs", lifespan=ciclo)


@app.get("/api/panel")
async def panel(peticion: Request) -> dict:
    return await consultas.panel(peticion.app.state.pool)


@app.get("/salud")
async def salud(peticion: Request) -> dict[str, str]:
    if not peticion.app.state.motor.vivo:
        raise HTTPException(503, "El planificador está parado")
    await peticion.app.state.pool.execute("SELECT 1")
    return {"estado": "ok"}


if PANEL.is_dir():
    app.mount("/", StaticFiles(directory=PANEL, html=True))
