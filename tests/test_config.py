from pathlib import Path

import pytest

from vigia.config import ConfigInvalida, leer
from vigia.semilla import LATENCIA

RAIZ = Path(__file__).parent.parent
BASE = '[[monitor]]\nnombre = "api"\nurl = "https://ejemplo.es"\n'


def escribir(tmp_path: Path, texto: str) -> Path:
    ruta = tmp_path / "vigia.toml"
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def test_la_configuracion_del_repositorio_es_valida():
    leer(RAIZ / "vigia.toml")


def test_la_demo_vigila_los_servicios_que_tienen_datos_inventados():
    config = leer(RAIZ / "demo" / "vigia.toml")
    assert [m.nombre for m in config.monitores] == list(LATENCIA)


def test_valores_por_defecto(tmp_path):
    m = leer(escribir(tmp_path, BASE)).monitores[0]
    assert (m.cada, m.tiempo_max, m.codigo, m.fallos) == (60, 4, 200, 2)


@pytest.mark.parametrize(
    ("texto", "mensaje"),
    [
        ("", "al menos un"),
        ("esto no es toml", "TOML válido"),
        (BASE + BASE, "mismo nombre: api"),
        (BASE + "cadda = 10", "no conozco la opción cadda"),
        (BASE + 'cada = "10"', "cada no puede ser '10'"),
        (BASE + "cada = 1", "5 segundos o más"),
        (BASE + "cada = 10\ntiempo_max = 10", "menor que cada"),
        (BASE + "fallos = 0", "1 o más"),
        (BASE.replace("https", "ftp"), "no es una dirección"),
        (BASE.replace("ejemplo.es", "[::1"), "api: .* no es una dirección"),
        (BASE.replace("ejemplo.es", "ejemplo.es:99999"), "api: .* no es una dirección"),
        (BASE.replace("ejemplo.es", "ejemplo.es:80a"), "api: .* no es una dirección"),
        (BASE.replace("ejemplo.es", "ejemplo .es"), "api: .* no es una dirección"),
        ('[[monitor]]\nnombre = "api"', "hacen falta nombre y url"),
        ('[avisos]\nwebhook = "hola"\n' + BASE, "avisos: el webhook no es"),
        ('[avisos]\nwebhook = "https://a.es\\n"\n' + BASE, "avisos: el webhook no es"),
    ],
)
def test_los_errores_dicen_que_esta_mal(tmp_path, texto, mensaje):
    with pytest.raises(ConfigInvalida, match=mensaje):
        leer(escribir(tmp_path, texto))


def test_el_webhook_secreto_manda_sobre_el_del_archivo_y_no_sale_en_los_errores(tmp_path):
    archivo = escribir(tmp_path, '[avisos]\nwebhook = "https://ejemplo.es/avisos"\n' + BASE)
    assert leer(archivo, "https://discord.com/api/webhooks/1/abc").webhook.endswith("/1/abc")
    assert leer(archivo, "").webhook == "https://ejemplo.es/avisos"
    with pytest.raises(ConfigInvalida) as error:
        leer(archivo, "discord.com/api/webhooks/1/abc")
    assert "abc" not in str(error.value)
