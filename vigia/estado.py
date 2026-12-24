"""Convierte chequeos sueltos en caídas y recuperaciones."""

from datetime import datetime, timedelta

import asyncpg

from vigia.comprobador import Resultado
from vigia.config import Monitor

TURNOS = 3  # un reinicio rápido se salta uno o dos; con más, ya no son chequeos seguidos


async def registrar(
    pool: asyncpg.Pool, m: Monitor, r: Resultado, avisar: bool, vigila_desde: datetime
) -> None:
    """Guarda el chequeo y, si cambia el estado, la caída y su aviso.

    Todo va en una transacción: o queda guardado entero o no queda nada. Por eso no puede
    haber una caída sin su aviso. `vigila_desde` es desde cuándo lleva Vigía sin pararse.
    """
    async with pool.acquire() as con, con.transaction():
        # FOR UPDATE: si llegan dos resultados del mismo monitor, el segundo espera.
        monitor = await con.fetchrow(
            "SELECT id, fallos_seguidos, fallando_desde FROM monitores "
            "WHERE nombre = $1 FOR UPDATE",
            m.nombre,
        )
        await con.execute(
            "INSERT INTO chequeos (monitor_id, fecha, ok, latencia_ms, motivo) "
            "VALUES ($1, $2, $3, $4, $5)",
            monitor["id"], r.fecha, r.ok, r.latencia_ms, r.motivo,
        )  # fmt: skip

        if r.ok:
            caida = await _recuperar(con, monitor["id"], r)
            tipo = "recuperacion"
        else:
            caida = await _fallar(con, monitor, m, r, vigila_desde)
            tipo = "caida"

        if caida and avisar:
            await con.execute("INSERT INTO avisos (caida_id, tipo) VALUES ($1, $2)", caida, tipo)


async def _recuperar(con: asyncpg.Connection, monitor_id: int, r: Resultado) -> int | None:
    await con.execute(
        "UPDATE monitores SET fallos_seguidos = 0, fallando_desde = NULL WHERE id = $1", monitor_id
    )
    return await con.fetchval(
        "UPDATE caidas SET fin = $2 WHERE monitor_id = $1 AND fin IS NULL RETURNING id",
        monitor_id, r.fecha,
    )  # fmt: skip


async def _fallar(
    con: asyncpg.Connection,
    monitor: asyncpg.Record,
    m: Monitor,
    r: Resultado,
    vigila_desde: datetime,
) -> int | None:
    # La caída empezó con el primer fallo de la racha, no cuando se confirma.
    seguidos, desde = 1, r.fecha
    if await _sigue_la_racha(con, monitor, m, r, vigila_desde):
        seguidos, desde = monitor["fallos_seguidos"] + 1, monitor["fallando_desde"]
    await con.execute(
        "UPDATE monitores SET fallos_seguidos = $2, fallando_desde = $3 WHERE id = $1",
        monitor["id"], seguidos, desde,
    )  # fmt: skip
    if seguidos < m.fallos:
        return None  # un fallo suelto puede ser un parpadeo de la red
    return await con.fetchval(
        "INSERT INTO caidas (monitor_id, inicio, motivo) VALUES ($1, $2, $3) "
        "ON CONFLICT DO NOTHING RETURNING id",
        monitor["id"], desde, r.motivo,
    )  # fmt: skip


async def _sigue_la_racha(
    con: asyncpg.Connection,
    monitor: asyncpg.Record,
    m: Monitor,
    r: Resultado,
    vigila_desde: datetime,
) -> bool:
    """¿Este fallo va seguido del anterior, o entre medias no miraba nadie?

    Si Vigía se apaga con un fallo apuntado y encuentra otro al volver, horas después, no se
    sabe qué pasó en ese rato: la racha empieza de nuevo.
    """
    if monitor["fallando_desde"] is None:
        return False
    # Si el anterior ya se ha purgado, vale el principio de la racha.
    anterior = await con.fetchval(
        "SELECT coalesce(max(fecha), $3) FROM chequeos WHERE monitor_id = $1 AND fecha <> $2",
        monitor["id"], r.fecha, monitor["fallando_desde"],
    )  # fmt: skip
    # Solo cuenta como parón si Vigía estuvo parada. Cuando muchos servicios no responden, los
    # chequeos se retrasan, y es justo entonces cuando no se puede dejar de avisar.
    return anterior >= vigila_desde or r.fecha - anterior <= TURNOS * timedelta(seconds=m.cada)
