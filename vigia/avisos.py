"""Entrega los avisos pendientes por webhook, con reintentos."""

import hashlib
import hmac
import json

import asyncpg
import httpx

MAX_INTENTOS = 10
TIEMPO_MAX = 10


def firmar(cuerpo: bytes, secreto: str) -> str:
    return "sha256=" + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()


async def enviar_siguiente(
    pool: asyncpg.Pool, cliente: httpx.AsyncClient, webhook: str, secreto: str | None
) -> bool:
    """Intenta entregar un aviso. Devuelve False si no había ninguno pendiente."""
    aviso = await _tomar(pool)
    if aviso is None:
        return False

    cuerpo = json.dumps(_mensaje(aviso), ensure_ascii=False).encode()
    cabeceras = {"content-type": "application/json"}
    if secreto:
        # Quien lo recibe puede comprobar que viene de aquí y que nadie lo ha cambiado.
        cabeceras["x-vigia-firma"] = firmar(cuerpo, secreto)
    try:
        respuesta = await cliente.post(
            webhook, content=cuerpo, headers=cabeceras, timeout=TIEMPO_MAX
        )
        error = None if respuesta.is_success else f"El webhook respondió {respuesta.status_code}"
    except httpx.HTTPError as fallo:
        error = f"No se pudo entregar: {type(fallo).__name__}"

    await pool.execute(
        "UPDATE avisos SET entregado = CASE WHEN $2::text IS NULL THEN now() END, error = $2 "
        "WHERE id = $1",
        aviso["id"], error,
    )  # fmt: skip
    return True


async def _tomar(pool: asyncpg.Pool) -> asyncpg.Record | None:
    # Antes de enviar ya se apunta el próximo intento: 5 s, 10 s, 20 s… hasta una hora. Si
    # el programa muere a mitad, el aviso vuelve a salir solo: puede llegar repetido, pero
    # no perderse. Una recuperación espera a que se haya entregado su caída.
    return await pool.fetchrow(
        """
        WITH siguiente AS (
            SELECT id FROM avisos a
            WHERE entregado IS NULL AND proximo_intento <= now() AND intentos < $1
              AND NOT EXISTS (
                  SELECT 1 FROM avisos previo
                  WHERE previo.caida_id = a.caida_id AND previo.id < a.id
                    AND previo.entregado IS NULL AND previo.intentos < $1
              )
            ORDER BY id LIMIT 1
            FOR UPDATE SKIP LOCKED
        ), tomado AS (
            UPDATE avisos a
            SET intentos = intentos + 1,
                proximo_intento = now() + least(
                    interval '5 seconds' * power(2, intentos), interval '1 hour'
                ) + make_interval(secs => $2)
            FROM siguiente WHERE a.id = siguiente.id
            RETURNING a.id, a.tipo, a.caida_id
        )
        SELECT t.id, t.tipo, m.nombre, m.url, c.motivo, c.inicio, c.fin
        FROM tomado t JOIN caidas c ON c.id = t.caida_id JOIN monitores m ON m.id = c.monitor_id
        """,
        MAX_INTENTOS, TIEMPO_MAX,
    )  # fmt: skip


def _mensaje(aviso: asyncpg.Record) -> dict:
    mensaje = {
        "id": aviso["id"],  # para que quien lo recibe descarte repetidos
        "tipo": aviso["tipo"],
        "servicio": aviso["nombre"],
        "url": aviso["url"],
        "motivo": aviso["motivo"],
        "inicio": aviso["inicio"].isoformat(),
    }
    if aviso["tipo"] == "recuperacion":
        mensaje["fin"] = aviso["fin"].isoformat()
        mensaje["segundos_caido"] = round((aviso["fin"] - aviso["inicio"]).total_seconds())
    return mensaje
