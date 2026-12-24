import json
from datetime import timedelta

import httpx
import pytest

from tests.test_estado import bien, mal, pasar
from vigia.avisos import _duracion, enviar_siguiente, firmar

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


DISCORD = "https://discord.com/api/webhooks/1/abc"
SLACK = "https://hooks.slack.com/services/T1/B1/abc"


def imitacion(peticion: httpx.Request) -> httpx.Response:
    """Contesta como Discord y Slack según su documentación: sin su campo, un error 400."""
    cuerpo = json.loads(peticion.content)
    if peticion.url.host == "discord.com":
        return httpx.Response(200 if 0 < len(cuerpo.get("content", "")) <= 2000 else 400)
    return httpx.Response(200, text="ok") if cuerpo.get("text") else httpx.Response(400)


async def lo_que_recibe(pool, url, contesta=imitacion) -> list[httpx.Request]:
    recibido = []

    def apuntar(peticion):
        recibido.append(peticion)
        return contesta(peticion)

    async with httpx.AsyncClient(transport=httpx.MockTransport(apuntar)) as cliente:
        while await enviar_siguiente(pool, cliente, url, None):
            pass
    assert await pool.fetchval("SELECT count(*) FROM avisos WHERE entregado IS NULL") == 0
    return recibido


async def test_a_discord_le_llega_un_mensaje_para_leer(pool, api_config):
    await pasar(pool, api_config, mal(0), mal(1), bien(5))
    recibido = await lo_que_recibe(pool, DISCORD)
    # <t:...:t> es la hora: Discord enseña a cada uno la de su país.
    assert [json.loads(p.content)["content"] for p in recibido] == [
        "🔴 **api** se ha caído (<t:1768208400:t>)\n"
        "Código 503 en vez de 200\n<http://ejemplo.test>",
        "🟢 **api** vuelve a funcionar\nHa estado caído 5 min",
    ]


async def test_a_slack_le_llega_un_mensaje_para_leer(pool, api_config):
    await pasar(pool, api_config, mal(0), mal(1), bien(5))
    recibido = await lo_que_recibe(pool, SLACK)
    assert [json.loads(p.content)["text"] for p in recibido] == [
        "🔴 *api* se ha caído (<!date^1768208400^{time}|09:00 UTC>)\n"
        "Código 503 en vez de 200\n<http://ejemplo.test>",
        "🟢 *api* vuelve a funcionar\nHa estado caído 5 min",
    ]


async def test_a_discord_se_le_pide_que_confirme_y_que_no_mencione_a_nadie(pool, api_config):
    await pasar(pool, api_config, mal(0), mal(1))
    [peticion] = await lo_que_recibe(pool, DISCORD + "?thread_id=7")
    assert dict(peticion.url.params) == {"thread_id": "7", "wait": "true"}
    assert json.loads(peticion.content)["allowed_mentions"] == {"parse": []}


async def test_en_slack_se_cambian_los_signos_que_usa_para_enlaces(pool, api_config):
    await pasar(pool, api_config, mal(0), mal(1))
    await pool.execute("UPDATE monitores SET nombre = 'A & <B>', url = 'http://a.test/?x=1&y=2'")
    [peticion] = await lo_que_recibe(pool, SLACK)
    texto = json.loads(peticion.content)["text"]
    assert "*A &amp; &lt;B&gt;*" in texto and "<http://a.test/?x=1&amp;y=2>" in texto


@pytest.mark.parametrize(
    ("url", "campo"),
    [
        ("https://ptb.discord.com/api/webhooks/1/abc", "content"),
        ("https://discordapp.com/api/webhooks/1/abc", "content"),
        ("https://midiscord.com/avisos", "servicio"),
        ("https://slack.com.ejemplo.es/services/avisos", "servicio"),
        # Un flujo de Slack recibe datos y los coloca él; una frase no le sirve.
        ("https://hooks.slack.com/triggers/T1/1/abc", "servicio"),
    ],
)
async def test_el_formato_depende_de_la_direccion(pool, api_config, url, campo):
    await pasar(pool, api_config, mal(0), mal(1))
    [peticion] = await lo_que_recibe(pool, url, lambda _: httpx.Response(200))
    assert campo in json.loads(peticion.content)


@pytest.mark.parametrize(
    ("segundos", "texto"),
    [(0, "0 s"), (59.6, "1 min"), (125, "2 min"), (3600, "1 h 0 min"), (93900, "26 h 5 min")],
)
def test_la_duracion_se_lee_de_un_vistazo(segundos, texto):
    assert _duracion(timedelta(seconds=segundos)) == texto
