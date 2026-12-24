import { type PointerEvent, useState } from 'react'
import type { Tramo } from './datos'
import { hora, ms } from './formato'

const ANCHO = 960
const ALTO = 120
const SUELO = ALTO - 14 // debajo van las marcas de fallo

/** El siguiente número redondo: 183 -> 200, 560 -> 600. */
function redondo(v: number): number {
  const base = 10 ** Math.floor(Math.log10(Math.max(v, 1)))
  return ([1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((n) => n * base >= v) ?? 10) * base
}

export function Grafica({ serie, nombre }: { serie: Tramo[]; nombre: string }) {
  const [elegido, setElegido] = useState<number | null>(null)
  const maximo = redondo(Math.max(1, ...serie.map((t) => t.p95 ?? 0)))
  const paso = ANCHO / serie.length
  const x = (i: number) => (i + 0.5) * paso
  const y = (v: number) => SUELO - (v / maximo) * (SUELO - 6)

  // Un tramo sin datos corta la línea: no se dibuja lo que no se midió.
  const linea = serie
    .map((t, i) => (t.p95 === null ? '' : `${serie[i - 1]?.p95 == null ? 'M' : 'L'}${x(i).toFixed(1)} ${y(t.p95).toFixed(1)}`))
    .join('')

  function mover(e: PointerEvent<SVGSVGElement>) {
    const caja = e.currentTarget.getBoundingClientRect()
    const i = Math.floor(((e.clientX - caja.left) / caja.width) * serie.length)
    setElegido(Math.min(serie.length - 1, Math.max(0, i)))
  }

  const t = elegido === null ? null : serie[elegido]
  const conFallos = serie.filter((s) => s.fallos > 0).length

  return (
    <figure className="grafica">
      <span className="escala">{ms(maximo)}</span>
      <svg
        viewBox={`0 0 ${ANCHO} ${ALTO}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`Latencia P95 de ${nombre} en las últimas 24 horas. Hubo fallos en ${conFallos} de ${serie.length} tramos de 15 minutos.`}
        onPointerMove={mover}
        onPointerLeave={() => setElegido(null)}
      >
        <line className="guia" x1="0" x2={ANCHO} y1={y(maximo)} y2={y(maximo)} />
        <line className="guia" x1="0" x2={ANCHO} y1={SUELO} y2={SUELO} />
        {serie.map((s, i) => s.fallos > 0 && <rect key={s.inicio} className="fallo" x={i * paso + 1} y={SUELO + 4} width={paso - 2} height="8" rx="1" />)}
        <path className="linea" d={linea} />
        {elegido !== null && <line className="cursor" x1={x(elegido)} x2={x(elegido)} y1="0" y2={SUELO} />}
      </svg>
      {t && elegido !== null && (
        <div className="globo" style={{ left: `${(x(elegido) / ANCHO) * 100}%` }} data-lado={elegido > serie.length / 2 ? 'izquierda' : 'derecha'}>
          <strong>{t.p95 === null ? 'Sin respuestas' : ms(t.p95)}</strong>
          <span>{hora(t.inicio)}</span>
          {t.fallos > 0 && (
            <span>
              {t.fallos} {t.fallos === 1 ? 'fallo' : 'fallos'}
            </span>
          )}
        </div>
      )}
      <figcaption>
        <span>hace 24 h</span>
        <span>ahora</span>
      </figcaption>
    </figure>
  )
}
