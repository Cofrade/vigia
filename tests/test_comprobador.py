import socket
import time

import pytest

from vigia.comprobador import MAX_CUERPO, comprobar, crear_cliente
from vigia.config import Monitor

pytestmark = pytest.mark.anyio


async def probar(url: str, **opciones):
    async with crear_cliente(5) as cliente:
        return await comprobar(cliente, Monitor("api", url, **opciones))


async def test_va_bien(servidor):
    r = await probar(servidor.url, contiene="bien")
    assert r.ok and 0 <= r.latencia_ms < 1000


async def test_codigo_inesperado_no_cuenta_para_la_latencia(servidor):
    servidor.codigo = 503
    r = await probar(servidor.url)
    assert (r.motivo, r.latencia_ms) == ("Código 503 en vez de 200", None)


async def test_una_redireccion_no_se_sigue(servidor):
    servidor.codigo = 301
    assert (await probar(servidor.url)).motivo == "Código 301 en vez de 200"
    assert (await probar(servidor.url, codigo=301)).ok


async def test_falta_el_texto_esperado(servidor):
    assert (await probar(servidor.url, contiene="pago")).motivo == "Falta «pago» en la respuesta"


async def test_demasiado_lento_si_guarda_la_latencia(servidor):
    servidor.tarda = 0.15
    r = await probar(servidor.url, lento=50)
    assert r.motivo.startswith("Lento") and r.latencia_ms >= 150


async def test_un_servidor_que_responde_gota_a_gota_no_nos_atrapa(servidor):
    servidor.gota_a_gota, servidor.cuerpo = True, b"x" * 200  # tardaría 10 segundos
    inicio = time.perf_counter()
    r = await probar(servidor.url, tiempo_max=0.4)
    assert r.motivo == "Sin respuesta en 0.4 s"
    assert time.perf_counter() - inicio < 1.5


async def test_una_descarga_enorme_se_corta(servidor):
    servidor.cuerpo = b"x" * MAX_CUERPO * 20 + b"fin"
    assert (await probar(servidor.url)).ok
    assert not (await probar(servidor.url, contiene="fin")).ok


async def test_nadie_escucha():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    assert (await probar(f"http://127.0.0.1:{puerto}/")).motivo == "No se puede conectar"


async def test_el_nombre_no_existe():
    assert (await probar("http://no-existe.invalid/")).motivo == "No se puede conectar"
