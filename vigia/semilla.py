"""Inventa las 24 horas anteriores para que la demo no empiece vacía. Solo con DEMO=true."""

import math
import random
from datetime import UTC, datetime, timedelta

import asyncpg

LATENCIA = {"Tienda": 70, "Pagos": 130, "Buscador": 260}


async def cargar(pool: asyncpg.Pool) -> None:
    azar = random.Random(3)
    ahora = datetime.now(UTC)
    # Una caída inventada de Pagos: empezó hace algo más de 5 horas y duró 23 minutos.
    inicio = ahora - timedelta(hours=5, minutes=20)
    fin = inicio + timedelta(minutes=23)

    async with pool.acquire() as con, con.transaction():
        if await con.fetchval("SELECT EXISTS (SELECT 1 FROM chequeos)"):
            return
        ids = {f["nombre"]: f["id"] for f in await con.fetch("SELECT id, nombre FROM monitores")}
        filas = []
        for nombre, base in LATENCIA.items():
            if nombre not in ids:
                continue
            for minuto in range(24 * 60, 0, -1):
                fecha = ahora - timedelta(minutes=minuto)
                caido = nombre == "Pagos" and inicio <= fecha < fin
                # Más tráfico y más lentitud a media tarde.
                carga = 1 + 0.5 * max(
                    0, math.sin((fecha.hour + fecha.minute / 60 - 11) / 12 * math.pi)
                )
                ms = round(base * carga * azar.lognormvariate(0, 0.22))
                motivo = "Código 503 en vez de 200" if caido else None
                filas.append((ids[nombre], fecha, not caido, None if caido else ms, motivo))
        await con.copy_records_to_table(
            "chequeos",
            records=filas,
            columns=["monitor_id", "fecha", "ok", "latencia_ms", "motivo"],
        )
        if "Pagos" in ids:
            await con.execute(
                "INSERT INTO caidas (monitor_id, inicio, fin, motivo) VALUES ($1, $2, $3, $4)",
                ids["Pagos"], inicio, fin, "Código 503 en vez de 200",
            )  # fmt: skip
