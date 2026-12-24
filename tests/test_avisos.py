import json

import httpx
import pytest

from tests.test_estado import bien, mal, pasar
from vigia.avisos import enviar_siguiente, firmar

pytestmark = pytest.mark.anyio


async def enviar(pool, url, secreto=None) -> bool:
    async with httpx.AsyncClient() as cliente:
        return await enviar_siguiente(pool, cliente, url, secreto)


async def adelantar_reloj(pool):
    await pool.execute("UPDATE avisos SET proximo_intento = now() WHERE entregado IS NULL")


async def test_entrega_la_caida_y_la_recuperacion_en_orden(pool, api_config, servidor):
    await pasar(pool, api_config, mal(0), mal(1), bien(5))
    assert await enviar(pool, servidor.url) and await enviar(pool, servidor.url)
    assert not await enviar(pool, servidor.url)

    caida, vuelta = (json.loads(cuerpo) for _, cuerpo in servidor.recibido)
    assert (caida["tipo"], caida["servicio"]) == ("caida", "api")
    assert (vuelta["tipo"], vuelta["segundos_caido"]) == ("recuperacion", 300)


async def test_si_falla_reintenta_cada_vez_mas_tarde(pool, api_config, servidor):
    await pasar(pool, api_config, mal(0), mal(1))
    servidor.codigo = 500
    esperas = []
    for _ in range(4):
        await adelantar_reloj(pool)
        assert await enviar(pool, servidor.url)
        esperas.append(
            await pool.fetchval(
                "SELECT round(extract(epoch FROM proximo_intento - now()))::int FROM avisos"
            )
        )
    assert esperas == [15, 20, 30, 50]  # 5, 10, 20 y 40, más los 10 que puede durar el envío
    assert not await enviar(pool, servidor.url)  # todavía no toca

    servidor.codigo = 204
    await adelantar_reloj(pool)
    await enviar(pool, servidor.url)
    aviso = await pool.fetchrow("SELECT * FROM avisos")
    assert aviso["entregado"] and aviso["error"] is None and aviso["intentos"] == 5


async def test_la_recuperacion_espera_a_que_llegue_la_caida(pool, api_config, servidor):
    await pasar(pool, api_config, mal(0), mal(1), bien(5))
    servidor.codigo = 500
    assert await enviar(pool, servidor.url)
    assert not await enviar(pool, servidor.url)
    assert [json.loads(c)["tipo"] for _, c in servidor.recibido] == ["caida"]


async def test_se_rinde_a_los_diez_intentos(pool, api_config, servidor):
    await pasar(pool, api_config, mal(0), mal(1))
    await pool.execute("UPDATE avisos SET intentos = 10")
    assert not await enviar(pool, servidor.url)


async def test_si_no_hay_nadie_al_otro_lado_el_aviso_no_se_pierde(pool, api_config):
    await pasar(pool, api_config, mal(0), mal(1))
    assert await enviar(pool, "http://127.0.0.1:9/")
    aviso = await pool.fetchrow("SELECT entregado, error FROM avisos")
    assert aviso["entregado"] is None and "ConnectError" in aviso["error"]


async def test_la_firma_permite_comprobar_quien_lo_envia(pool, api_config, servidor):
    await pasar(pool, api_config, mal(0), mal(1))
    await enviar(pool, servidor.url, secreto="s3creto")
    cabeceras, cuerpo = servidor.recibido[0]
    assert cabeceras["x-vigia-firma"] == firmar(cuerpo, "s3creto")
    assert cabeceras["x-vigia-firma"] != firmar(cuerpo + b" ", "s3creto")
