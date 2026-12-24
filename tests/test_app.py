"""La aplicación entera: configuración, motor, avisos y API, contra un servicio real."""

import asyncio
from datetime import timedelta

import httpx
import pytest

from tests.conftest import URL_DB, levantar
from vigia.app import app, ciclo
from vigia.motor import Motor

pytestmark = pytest.mark.anyio


async def test_de_la_caida_a_la_recuperacion(pool, servidor, tmp_path, monkeypatch):
    async with levantar() as buzon:
        archivo = tmp_path / "vigia.toml"
        archivo.write_text(
            f'[[monitor]]\nnombre = "api"\nurl = "{servidor.url}"\ncada = 5\nfallos = 1\n',
            encoding="utf-8",
        )
        monkeypatch.setenv("VIGIA_CONFIG", str(archivo))
        monkeypatch.setenv("DATABASE_URL", URL_DB)
        monkeypatch.setenv("WEBHOOK_URL", buzon.url)
        servidor.codigo = 500

        transporte = httpx.ASGITransport(app)
        async with ciclo(app), httpx.AsyncClient(transport=transporte, base_url="http://v") as web:

            async def ver() -> dict:
                return (await web.get("/api/panel")).json()

            async with asyncio.timeout(6):
                while not (datos := await ver())["caidas"]:
                    await asyncio.sleep(0.1)
            m = datos["monitores"][0]
            assert m["caido_desde"] and m["motivo"] == "Código 500 en vez de 200"
            assert m["disponible"] == pytest.approx(0, abs=0.01) and m["p95"] is None
            assert len(m["serie"]) == 96 and m["serie"][-1]["fallos"] >= 1

            servidor.codigo = 200
            await pool.execute("UPDATE monitores SET proximo = now()")
            async with asyncio.timeout(10):
                while (datos := await ver())["caidas"][0]["avisos_entregados"] < 2:
                    await asyncio.sleep(0.1)
            assert datos["monitores"][0]["caido_desde"] is None
            assert datos["monitores"][0]["p95"] > 0
            assert (await web.get("/salud")).json() == {"estado": "ok"}


async def test_salud_avisa_si_el_planificador_se_para(pool, api_config):
    app.state.pool, app.state.motor = pool, Motor(pool, api_config)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://v") as web:
        assert (await web.get("/salud")).status_code == 200
        app.state.motor.ultimo_latido -= timedelta(seconds=60)
        assert (await web.get("/salud")).status_code == 503


async def test_la_api_no_tiene_ninguna_ruta_que_escriba():
    metodos = {m for ruta in app.routes for m in (getattr(ruta, "methods", None) or [])}
    assert metodos <= {"GET", "HEAD"}
