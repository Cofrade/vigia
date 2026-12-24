"""Lo que enseña el panel: las últimas 24 horas, en tramos de 15 minutos."""

import asyncpg

MONITORES = """
SELECT m.id, m.nombre, m.url,
       extract(epoch FROM m.cada)::float AS cada,
       ultimo.fecha AS ultimo_chequeo, ultimo.latencia_ms, ultimo.ok AS ultimo_ok,
       dia.p50, dia.p95,
       1 - (extract(epoch FROM tiempo.caido)
            / nullif(extract(epoch FROM tiempo.vigilado), 0))::float AS disponible,
       caida.inicio AS caido_desde, caida.motivo
FROM monitores m
LEFT JOIN LATERAL (
    SELECT fecha, latencia_ms, ok FROM chequeos
    WHERE monitor_id = m.id ORDER BY fecha DESC LIMIT 1
) ultimo ON true
LEFT JOIN LATERAL (
    SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY latencia_ms) AS p50,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY latencia_ms) AS p95
    FROM chequeos WHERE monitor_id = m.id AND fecha > now() - interval '24 hours'
) dia ON true
-- La disponibilidad se mide en tiempo caído, no en chequeos fallidos: así no depende
-- de cada cuánto se comprueba. Cada chequeo vale hasta el siguiente. Si ese llega con más de
-- cinco minutos de retraso se da por hecho que Vigía estaba parada: entonces solo vale su
-- turno, y el resto del rato no cuenta ni a favor ni en contra.
LEFT JOIN LATERAL (
    SELECT range_agg(tstzrange(inicio, fin)) AS ratos_caido FROM caidas
    -- Si se corrige el reloj, un fin puede quedar antes que su inicio, y tstzrange fallaría.
    WHERE monitor_id = m.id
        AND coalesce(fin, now()) > greatest(inicio, now() - interval '24 hours')
) caidas_dia ON true
LEFT JOIN LATERAL (
    SELECT sum(rato) AS vigilado,
           coalesce(sum(rato) FILTER (WHERE fecha <@ ratos_caido), '0') AS caido
    FROM (
        SELECT fecha, lead(fecha, 1, now()) OVER (ORDER BY fecha) - fecha AS hasta_el_siguiente
        FROM chequeos
        WHERE monitor_id = m.id AND fecha BETWEEN now() - interval '24 hours' AND now()
    ) chequeo
    CROSS JOIN LATERAL (
        SELECT CASE WHEN hasta_el_siguiente > m.cada + interval '5 minutes' THEN m.cada
                    ELSE hasta_el_siguiente END AS rato
    ) vale
) tiempo ON true
LEFT JOIN caidas caida ON caida.monitor_id = m.id AND caida.fin IS NULL
WHERE m.activo
ORDER BY caida.inicio IS NULL, m.id
"""

# generate_series pone también los tramos sin datos: en la gráfica se ven como un hueco,
# en vez de unir con una línea dos momentos entre los que no se midió nada.
SERIE = """
SELECT m.id, tramo,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY c.latencia_ms) AS p95,
       count(*) FILTER (WHERE NOT c.ok) AS fallos
FROM monitores m
CROSS JOIN generate_series(
    date_bin('15 minutes', now(), 'epoch') - interval '23 hours 45 minutes',
    date_bin('15 minutes', now(), 'epoch'),
    interval '15 minutes'
) AS tramo
LEFT JOIN chequeos c
    ON c.monitor_id = m.id AND c.fecha >= tramo AND c.fecha < tramo + interval '15 minutes'
WHERE m.activo
GROUP BY m.id, tramo ORDER BY m.id, tramo
"""

CAIDAS = """
SELECT c.id, m.nombre, c.inicio, c.fin, c.motivo,
       (SELECT count(*) FROM avisos a WHERE a.caida_id = c.id) AS avisos,
       (SELECT count(*) FROM avisos a WHERE a.caida_id = c.id AND a.entregado IS NOT NULL)
           AS avisos_entregados
FROM caidas c JOIN monitores m ON m.id = c.monitor_id
ORDER BY c.inicio DESC LIMIT 20
"""


async def panel(pool: asyncpg.Pool) -> dict:
    async with pool.acquire() as con, con.transaction(readonly=True, isolation="repeatable_read"):
        # Una sola foto de la base: las tres consultas ven exactamente los mismos datos.
        ahora = await con.fetchval("SELECT now()")
        monitores = [dict(f) for f in await con.fetch(MONITORES)]
        serie = await con.fetch(SERIE)
        caidas = [dict(f) for f in await con.fetch(CAIDAS)]
    for m in monitores:
        m["serie"] = [
            {"inicio": f["tramo"], "p95": f["p95"], "fallos": f["fallos"]}
            for f in serie
            if f["id"] == m["id"]
        ]
    return {"ahora": ahora, "monitores": monitores, "caidas": caidas}
