import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from vigia import db
from vigia.comprobador import Resultado
from vigia.config import Config, Monitor
from vigia.estado import registrar

pytestmark = pytest.mark.anyio
INICIO = datetime(2026, 1, 12, 9, 0, tzinfo=UTC)


def bien(minuto: int) -> Resultado:
    return Resultado(INICIO + timedelta(minutes=minuto), latencia_ms=80)


def mal(minuto: int) -> Resultado:
    return Resultado(INICIO + timedelta(minutes=minuto), motivo="Código 503 en vez de 200")


async def pasar(pool, config, *resultados, avisar=True):
    for r in resultados:
        await registrar(pool, config.monitores[0], r, avisar)


async def tipos(pool) -> list[str]:
    return [f["tipo"] for f in await pool.fetch("SELECT tipo FROM avisos ORDER BY id")]


async def test_un_fallo_suelto_no_es_una_caida(pool, api_config):
    await pasar(pool, api_config, mal(0), bien(1), mal(2), bien(3))
    assert await pool.fetchval("SELECT count(*) FROM caidas") == 0
    assert await tipos(pool) == []


async def test_la_caida_empieza_en_el_primer_fallo_y_avisa_una_vez(pool, api_config):
    await pasar(pool, api_config, bien(0), mal(1), mal(2), mal(3), mal(4))
    caida = await pool.fetchrow("SELECT * FROM caidas")
    assert (caida["inicio"], caida["fin"]) == (mal(1).fecha, None)
    assert await tipos(pool) == ["caida"]


async def test_se_recupera_y_puede_volver_a_caer(pool, api_config):
    await pasar(pool, api_config, mal(0), mal(1), bien(2), bien(3), mal(4), mal(5))
    caidas = await pool.fetch("SELECT inicio, fin FROM caidas ORDER BY id")
    assert [(c["inicio"].minute, c["fin"] and c["fin"].minute) for c in caidas] == [
        (0, 2),
        (4, None),
    ]
    assert await tipos(pool) == ["caida", "recuperacion", "caida"]


async def test_dos_resultados_a_la_vez_no_abren_dos_caidas(pool, api_config):
    await asyncio.gather(*(pasar(pool, api_config, mal(n)) for n in range(8)))
    assert await pool.fetchval("SELECT count(*) FROM caidas") == 1
    assert await pool.fetchval("SELECT fallos_seguidos FROM monitores") == 8
    assert await tipos(pool) == ["caida"]


async def test_si_no_se_puede_guardar_el_aviso_tampoco_queda_la_caida(pool, api_config):
    await pasar(pool, api_config, mal(0))
    await pool.execute("ALTER TABLE avisos RENAME TO avisos_rota")
    with pytest.raises(Exception, match="avisos"):
        await pasar(pool, api_config, mal(1))
    await pool.execute("ALTER TABLE avisos_rota RENAME TO avisos")
    assert await pool.fetchval("SELECT count(*) FROM caidas") == 0
    assert await pool.fetchval("SELECT count(*) FROM chequeos") == 1

    await pasar(pool, api_config, mal(2))  # al siguiente chequeo se detecta igual
    assert await tipos(pool) == ["caida"]


async def test_quitar_un_monitor_cierra_su_caida_y_conserva_el_historial(pool, api_config):
    await pasar(pool, api_config, mal(0), mal(1))
    await db.preparar(pool, Config((Monitor("otra", "http://otra.test"),)))
    assert await pool.fetchval("SELECT fin IS NOT NULL FROM caidas")
    assert await pool.fetchval("SELECT count(*) FROM chequeos") == 2
    activos = await pool.fetch("SELECT nombre FROM monitores WHERE activo")
    assert [f["nombre"] for f in activos] == ["otra"]
