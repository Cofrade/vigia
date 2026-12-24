"""Tres servicios de mentira para probar Vigía, y un buzón que recibe sus avisos.

curl -X POST http://localhost:9000/romper      tumba Pagos
curl -X POST http://localhost:9000/arreglar    lo levanta
curl http://localhost:9000/avisos              enseña los avisos recibidos
"""

import asyncio
import random

from fastapi import FastAPI, Request, Response

app = FastAPI(title="Servicios de prueba")
app.state.roto = False
app.state.avisos = []


async def tardar(ms: float) -> None:
    await asyncio.sleep(ms * random.lognormvariate(0, 0.25) / 1000)


@app.get("/tienda")
async def tienda() -> dict[str, str]:
    await tardar(60)
    return {"estado": "abierta"}


@app.get("/buscador")
async def buscador() -> dict[str, int]:
    await tardar(240)
    return {"resultados": 42}


@app.get("/pagos")
async def pagos(respuesta: Response) -> dict[str, str]:
    await tardar(120)
    if app.state.roto:
        respuesta.status_code = 503
        return {"pago": "rechazado"}
    return {"pago": "aceptado"}


@app.post("/romper")
async def romper() -> dict[str, str]:
    app.state.roto = True
    return {"pagos": "roto"}


@app.post("/arreglar")
async def arreglar() -> dict[str, str]:
    app.state.roto = False
    return {"pagos": "arreglado"}


@app.post("/avisos", status_code=204)
async def recibir(peticion: Request) -> None:
    app.state.avisos.append(await peticion.json())
    del app.state.avisos[:-20]


@app.get("/avisos")
async def ver_avisos() -> list[dict]:
    return app.state.avisos
