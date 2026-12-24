import pytest

from vigia.consultas import panel

pytestmark = pytest.mark.anyio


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


async def test_la_disponibilidad_mide_tiempo_y_no_chequeos(pool, api_config):
    await pool.execute(
        "INSERT INTO chequeos VALUES (1, now() - interval '10 hours', true, 50, NULL)"
    )
    # Una hora caído hace poco, y otra caída anterior a que empezara la ventana.
    await pool.execute(
        "INSERT INTO caidas (monitor_id, inicio, fin, motivo) VALUES "
        "(1, now() - interval '3 hours', now() - interval '2 hours', 'x'), "
        "(1, now() - interval '50 hours', now() - interval '40 hours', 'x')"
    )
    assert (await panel(pool))["monitores"][0]["disponible"] == pytest.approx(0.9)


async def test_un_monitor_sin_chequeos_no_inventa_numeros(pool, api_config):
    m = (await panel(pool))["monitores"][0]
    assert (m["p95"], m["disponible"], m["ultimo_ok"]) == (None, None, None)
