import { type Caida, type Monitor, usePanel } from './datos'
import { duracion, fecha, ms, porcentaje, segundosEntre } from './formato'
import { Grafica } from './Grafica'

export function App() {
  const { panel, sinConexion } = usePanel()

  if (!panel) {
    return (
      <main>
        <h1>{sinConexion ? 'No hay conexión con Vigía' : 'Cargando'}</h1>
        {sinConexion && <p className="ayuda">Comprueba que está en marcha. Esta página lo seguirá intentando.</p>}
      </main>
    )
  }

  const caidos = panel.monitores.filter((m) => m.caido_desde)
  return (
    <main>
      <header>
        <h1 className={caidos.length ? 'mal' : ''}>{titular(caidos)}</h1>
        <p className="ayuda" role="status">
          {sinConexion ? 'Se ha perdido la conexión con Vigía. Esto es lo último que se supo.' : 'Latencia P95 y fallos de las últimas 24 horas.'}
        </p>
      </header>
      <ul className="monitores">
        {panel.monitores.map((m) => (
          <Fila key={m.id} monitor={m} ahora={panel.ahora} />
        ))}
      </ul>
      <section>
        <h2>Caídas</h2>
        {panel.caidas.length ? <Caidas caidas={panel.caidas} ahora={panel.ahora} /> : <p className="ayuda">Todavía no ha habido ninguna.</p>}
      </section>
    </main>
  )
}

function titular(caidos: Monitor[]): string {
  if (caidos.length === 0) return 'Todo funciona'
  if (caidos.length === 1) return `${caidos[0]!.nombre} está caído`
  return `${caidos.length} servicios caídos`
}

function Fila({ monitor: m, ahora }: { monitor: Monitor; ahora: string }) {
  return (
    <li>
      <div className="quien">
        <h2>{m.nombre}</h2>
        <Estado monitor={m} ahora={ahora} />
        <span className="url">{m.url}</span>
      </div>
      <Grafica serie={m.serie} nombre={m.nombre} />
      <dl>
        <dt>P95</dt>
        <dd>{ms(m.p95)}</dd>
        <dt>Mediana</dt>
        <dd>{ms(m.p50)}</dd>
        <dt>Disponible</dt>
        <dd>{porcentaje(m.disponible)}</dd>
      </dl>
    </li>
  )
}

function Estado({ monitor: m, ahora }: { monitor: Monitor; ahora: string }) {
  if (m.caido_desde) {
    return (
      <span className="estado mal">
        ▲ Caído hace {duracion(segundosEntre(m.caido_desde, ahora))}
        <br />
        {m.motivo}
      </span>
    )
  }
  if (m.ultimo_ok === null) return <span className="estado">Esperando el primer chequeo</span>
  // Un fallo que aún no es una caída: se enseña, pero sin alarma.
  if (!m.ultimo_ok) return <span className="estado">◆ Ha fallado el último chequeo</span>
  return <span className="estado bien">● Funciona</span>
}

function Caidas({ caidas, ahora }: { caidas: Caida[]; ahora: string }) {
  return (
    <div className="tabla">
      <table>
        <thead>
          <tr>
            <th scope="col">Servicio</th>
            <th scope="col">Motivo</th>
            <th scope="col">Empezó</th>
            <th scope="col">Duró</th>
            <th scope="col">Avisos</th>
          </tr>
        </thead>
        <tbody>
          {caidas.map((c) => (
            <tr key={c.id}>
              <th scope="row">{c.nombre}</th>
              <td>{c.motivo}</td>
              <td>{fecha(c.inicio)}</td>
              <td className={c.fin ? '' : 'mal'}>
                {c.fin ? duracion(segundosEntre(c.inicio, c.fin)) : `${duracion(segundosEntre(c.inicio, ahora))}, sigue caído`}
              </td>
              <td>{avisos(c)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function avisos(c: Caida): string {
  if (c.avisos === 0) return 'Sin aviso'
  if (c.avisos_entregados === c.avisos) return c.avisos === 1 ? 'Entregado' : 'Entregados'
  return `${c.avisos - c.avisos_entregados} pendiente${c.avisos - c.avisos_entregados === 1 ? '' : 's'}`
}
