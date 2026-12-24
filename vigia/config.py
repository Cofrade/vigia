"""Lee vigia.toml y se queja pronto y claro si algo está mal."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


class ConfigInvalida(Exception):
    pass


@dataclass(frozen=True)
class Monitor:
    nombre: str
    url: str
    cada: float = 60
    tiempo_max: float = 4
    codigo: int = 200
    contiene: str | None = None
    lento: int | None = None
    fallos: int = 2


NUMERO = (int, float)
TIPOS = {
    "nombre": str,
    "url": str,
    "cada": NUMERO,
    "tiempo_max": NUMERO,
    "codigo": int,
    "contiene": str,
    "lento": int,
    "fallos": int,
}


@dataclass(frozen=True)
class Config:
    monitores: tuple[Monitor, ...]
    webhook: str | None = None
    guardar_dias: int = 30


def leer(ruta: Path, webhook: str | None = None) -> Config:
    """El `webhook` que se pase manda sobre el del archivo, que va a Git y no guarda secretos."""
    try:
        datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigInvalida(f"No existe el archivo {ruta}") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigInvalida(f"{ruta} no es TOML válido: {error}") from None

    monitores = tuple(_monitor(m) for m in datos.get("monitor", []))
    if not monitores:
        raise ConfigInvalida("Falta al menos un [[monitor]]")
    nombres = [m.nombre for m in monitores]
    if repetidos := {n for n in nombres if nombres.count(n) > 1}:
        raise ConfigInvalida(f"Hay monitores con el mismo nombre: {', '.join(sorted(repetidos))}")

    webhook = webhook or datos.get("avisos", {}).get("webhook")
    if webhook and not _es_url(webhook):
        # Sin enseñarla: la dirección de Discord o la de Slack es una contraseña.
        raise ConfigInvalida("avisos: el webhook no es una dirección http o https")
    return Config(monitores, webhook, datos.get("guardar_dias", 30))


def _monitor(datos: dict) -> Monitor:
    nombre = datos.get("nombre") or "sin nombre"
    if sobran := set(datos) - set(TIPOS):
        raise ConfigInvalida(f"{nombre}: no conozco la opción {', '.join(sorted(sobran))}")
    for opcion, valor in datos.items():
        if not isinstance(valor, TIPOS[opcion]) or isinstance(valor, bool):
            raise ConfigInvalida(f"{nombre}: {opcion} no puede ser {valor!r}")
    if not datos.get("nombre") or not datos.get("url"):
        raise ConfigInvalida(f"{nombre}: hacen falta nombre y url")

    m = Monitor(**datos)
    if not _es_url(m.url):
        raise ConfigInvalida(f"{nombre}: «{m.url}» no es una dirección http o https")
    if m.cada < 5:
        raise ConfigInvalida(f"{nombre}: cada tiene que ser de 5 segundos o más")
    if not 0 < m.tiempo_max < m.cada:
        # Si un chequeo pudiera durar más que el intervalo, se pisaría con el siguiente.
        raise ConfigInvalida(f"{nombre}: tiempo_max tiene que ser menor que cada")
    if m.fallos < 1:
        raise ConfigInvalida(f"{nombre}: fallos tiene que ser 1 o más")
    return m


def _es_url(url: str) -> bool:
    try:
        partes = urlsplit(url)
        partes.port  # noqa: B018  Python no mira si el puerto es válido hasta que se pide
    except ValueError:  # un corchete sin cerrar o un puerto imposible
        return False
    if " " in url or not url.isprintable():  # urlsplit perdona un salto de línea; httpx, no
        return False
    return partes.scheme in ("http", "https") and bool(partes.hostname)
