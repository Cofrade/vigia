import pytest

from vigia.consultas import panel

pytestmark = pytest.mark.anyio


@pytest.fixture
async def ahora(pool):
    return await pool.fetchval("SELECT now()")


async def vigilar(pool, ahora, desde: str, hasta: str, cada: str = "1 minute"):
    """Un chequeo cada `cada`, entre hace `desde` y hace `hasta`."""
    await pool.execute(
        "INSERT INTO chequeos SELECT 1, fecha, true, 50, NULL FROM generate_series("
        f"$1::timestamptz - interval '{desde}', $1 - interval '{hasta}', '{cada}') fecha",
        ahora,
    )


async def caer(pool, ahora, desde: str, hasta: str | None):
    fin = f"$1 - interval '{hasta}'" if hasta else "NULL"
    await pool.execute(
        "INSERT INTO caidas (monitor_id, inicio, fin, motivo) "
        f"VALUES (1, $1::timestamptz - interval '{desde}', {fin}, 'x')",
        ahora,
    )


async def disponible(pool) -> float:
    return (await panel(pool))["monitores"][0]["disponible"]


async def test_p95_y_huecos_sin_datos(pool, api_config):
    # 100 respuestas de 1 a 100 ms hace una hora, y un fallo sin latencia.
    await pool.execute(
        "INSERT INTO chequeos SELECT 1, now() - interval '1 hour', true, n, NULL "
        "FROM generate_series(1, 100) n"
    )
    await pool.execute(
        "INSERT INTO chequeos VALUES (1, now() - interval '1 hour', false, NULL, 'x')"
    )
    m = (await panel(pool))["monitores"][0]
    assert (m["p50"], m["p95"]) == (50.5, pytest.approx(95.05))
    con_datos = [t for t in m["serie"] if t["p95"] is not None]
    assert len(m["serie"]) == 96 and len(con_datos) == 1
    assert con_datos[0]["fallos"] == 1


@pytest.mark.parametrize("cada", ["5 seconds", "1 minute"])
async def test_la_disponibilidad_mide_tiempo_y_no_chequeos(pool, api_config, ahora, cada):
    await pool.execute("UPDATE monitores SET cada = '5 seconds'")  # antes podía ser otro
    await vigilar(pool, ahora, "10 hours", "0 hours", cada)
    await caer(pool, ahora, "3 hours", "2 hours")
    # Lo de hace más de 24 horas no cuenta.
    await vigilar(pool, ahora, "50 hours", "40 hours")
    await caer(pool, ahora, "50 hours", "40 hours")
    assert await disponible(pool) == pytest.approx(0.9, abs=0.001)


async def test_el_tiempo_sin_vigilar_no_cuenta(pool, api_config, ahora):
    # Hace 20 horas vigiló dos, una de ellas con el servicio caído. Después se apagó.
    await vigilar(pool, ahora, "20 hours", "18 hours")
    await caer(pool, ahora, "19 hours", "18 hours")
    assert await disponible(pool) == pytest.approx(0.5, abs=0.01)


async def test_de_una_caida_que_cruza_un_paron_solo_cuenta_lo_que_se_vio(pool, api_config, ahora):
    # Una hora bien y otra caído, media hora apagada y, al volver, otra hora caído.
    await vigilar(pool, ahora, "210 minutes", "90 minutes")
    await vigilar(pool, ahora, "60 minutes", "0 minutes")
    await caer(pool, ahora, "150 minutes", None)
    assert await disponible(pool) == pytest.approx(1 / 3, abs=0.01)


async def test_si_los_chequeos_van_con_retraso_la_caida_cuenta_entera(pool, api_config, ahora):
    # Con muchos servicios sin responder se espacian: tocaban cada minuto y llegan cada seis.
    await vigilar(pool, ahora, "10 hours", "61 minutes")
    await vigilar(pool, ahora, "60 minutes", "0 minutes", "6 minutes")
    await caer(pool, ahora, "60 minutes", None)
    assert await disponible(pool) == pytest.approx(0.9, abs=0.001)


async def test_cada_servicio_cuenta_solo_lo_suyo(pool, api_config, ahora):
    await vigilar(pool, ahora, "10 hours", "0 hours")
    await caer(pool, ahora, "10 hours", "9 hours")
    # Otro sin caídas, que se vigila desde cinco horas antes.
    await pool.execute("INSERT INTO monitores (nombre, url, cada) VALUES ('b', 'x', '1 minute')")
    await pool.execute(
        "INSERT INTO chequeos SELECT 2, fecha - interval '5 hours', true, 50, NULL FROM chequeos"
    )
    a, b = (await panel(pool))["monitores"]
    assert (a["disponible"], b["disponible"]) == (pytest.approx(0.9, abs=0.001), 1)


async def test_corregir_el_reloj_no_rompe_el_panel(pool, api_config, ahora):
    # Iba una hora adelantado: quedan chequeos en el futuro y una caída que acaba antes de empezar.
    await vigilar(pool, ahora, "10 hours", "-1 hours")
    await caer(pool, ahora, "1 hour", "2 hours")
    assert await disponible(pool) == 1


async def test_un_monitor_sin_chequeos_no_inventa_numeros(pool, api_config):
    m = (await panel(pool))["monitores"][0]
    assert (m["p95"], m["disponible"], m["ultimo_ok"]) == (None, None, None)
