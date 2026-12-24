from datetime import timedelta
from importlib.resources import files

import asyncpg

from vigia.config import Config

ESQUEMA = files("vigia").joinpath("esquema.sql").read_text(encoding="utf-8")


async def preparar(pool: asyncpg.Pool, config: Config) -> None:
    """Crea las tablas que falten y deja los monitores como dice el archivo."""
    async with pool.acquire() as con, con.transaction():
        # Un cerrojo para que dos copias que arrancan a la vez no se estorben.
        await con.execute("SELECT pg_advisory_xact_lock(8417)")
        await con.execute(ESQUEMA)
        await con.executemany(
            """
            INSERT INTO monitores (nombre, url, cada) VALUES ($1, $2, $3)
            ON CONFLICT (nombre) DO UPDATE
                SET url = excluded.url, cada = excluded.cada, activo = true,
                    proximo = least(monitores.proximo, now() + excluded.cada)
            """,
            [(m.nombre, m.url, timedelta(seconds=m.cada)) for m in config.monitores],
        )
        # Los que ya no están en el archivo se apagan, pero su historial se conserva. Si
        # tenían una caída abierta se cierra: nadie va a comprobar ya si se recuperan.
        await con.execute(
            """
            WITH apagados AS (
                UPDATE monitores
                SET activo = false, fallos_seguidos = 0, fallando_desde = NULL
                WHERE activo AND nombre <> ALL ($1::text[])
                RETURNING id
            )
            UPDATE caidas SET fin = now()
            WHERE fin IS NULL AND monitor_id IN (SELECT id FROM apagados)
            """,
            [m.nombre for m in config.monitores],
        )
