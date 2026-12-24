from pathlib import Path

import pytest

from vigia.config import ConfigInvalida, leer

BASE = '[[monitor]]\nnombre = "api"\nurl = "https://ejemplo.es"\n'


def escribir(tmp_path: Path, texto: str) -> Path:
    ruta = tmp_path / "vigia.toml"
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def test_la_configuracion_del_repositorio_es_valida():
    config = leer(Path(__file__).parent.parent / "vigia.toml")
    assert [m.nombre for m in config.monitores] == ["Tienda", "Pagos", "Buscador"]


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
        ('[avisos]\nwebhook = "hola"\n' + BASE, "avisos: «hola»"),
    ],
)
def test_los_errores_dicen_que_esta_mal(tmp_path, texto, mensaje):
    with pytest.raises(ConfigInvalida, match=mensaje):
        leer(escribir(tmp_path, texto))
