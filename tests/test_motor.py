import asyncio
from contextlib import asynccontextmanager, suppress

import pytest

from tests.conftest import levantar
from vigia import db
from vigia.config import Config, Monitor
from vigia.motor import Motor

pytestmark = pytest.mark.anyio


@asynccontextmanager
async def en_marcha(pool, config):
    await db.preparar(pool, config)
    motor = Motor(pool, config)
    tarea = asyncio.create_task(motor.correr())
    try:
        yield motor
    finally:
        tarea.cancel()
        with suppress(asyncio.CancelledError):
            await tarea


async def esperar(condicion, segundos: float = 8):
    async with asyncio.timeout(segundos):
        while not await condicion():
            await asyncio.sleep(0.05)


async def test_un_servicio_lento_no_retrasa_a_los_demas(pool, servidor):
    async with levantar() as atascado:
        atascado.tarda = 3
        config = Config(
            (
                Monitor("atascado", atascado.url, cada=5, tiempo_max=4),
                Monitor("rapido", servidor.url, cada=0.5),
            )
        )
        async with en_marcha(pool, config):
            await asyncio.sleep(2.5)
            cuenta = dict(
                await pool.fetch(
                    "SELECT nombre, count(c.*) FROM monitores m "
                    "LEFT JOIN chequeos c ON c.monitor_id = m.id GROUP BY nombre"
                )
            )
    assert cuenta["atascado"] == 0
    assert cuenta["rapido"] >= 3


async def test_comprueba_muchos_a_la_vez_pero_con_un_tope(pool, servidor):
    servidor.tarda = 0.4
    config = Config(tuple(Monitor(f"m{n}", servidor.url, cada=60) for n in range(50)))

    async def todos():
        return await pool.fetchval("SELECT count(*) FROM chequeos") == 50

    async with en_marcha(pool, config):
        await esperar(todos)
    assert 10 <= servidor.maximo_a_la_vez <= 20


async def test_dos_copias_se_reparten_el_trabajo(pool, servidor):
    config = Config(tuple(Monitor(f"m{n}", servidor.url, cada=60) for n in range(40)))
    await db.preparar(pool, config)
    async with pool.acquire() as otra_copia, otra_copia.transaction():
        # Otra copia está a mitad de tomar diez monitores y aún no ha confirmado.
        suyos = await otra_copia.fetch(
            "SELECT nombre FROM monitores ORDER BY proximo LIMIT 10 FOR UPDATE"
        )
        async with asyncio.timeout(2):  # no se queda esperando a que termine
            mios = await Motor(pool, config).tomar_pendientes(40)
    assert len(mios) == 30
    assert not set(mios) & {f["nombre"] for f in suyos}


async def test_sigue_vivo_si_la_base_falla_un_momento(pool, servidor):
    config = Config((Monitor("api", servidor.url, cada=0.5),))

    async def hay_chequeos():
        return await pool.fetchval("SELECT count(*) FROM chequeos") > 0

    async with en_marcha(pool, config) as motor:
        await esperar(hay_chequeos)
        await pool.execute("ALTER TABLE monitores RENAME TO rota")
        await asyncio.sleep(1)
        await pool.execute("ALTER TABLE rota RENAME TO monitores")
        await pool.execute("DELETE FROM chequeos")
        await esperar(hay_chequeos)
        assert motor.vivo


async def test_purga_lo_antiguo(pool, api_config):
    await pool.execute(
        "INSERT INTO chequeos (monitor_id, fecha, ok) "
        "SELECT id, now() - d * interval '1 day', true FROM monitores, generate_series(1, 40) d"
    )
    await Motor(pool, api_config).purgar()
    assert await pool.fetchval("SELECT count(*) FROM chequeos") in (29, 30)
