export function duracion(segundos: number): string {
  const s = Math.max(0, Math.round(segundos))
  if (s < 60) return `${s} s`
  const min = Math.floor(s / 60)
  if (min < 60) return `${min} min`
  const h = Math.floor(min / 60)
  return min % 60 ? `${h} h ${min % 60} min` : `${h} h`
}

export const segundosEntre = (desde: string, hasta: string) => (Date.parse(hasta) - Date.parse(desde)) / 1000

export const ms = (v: number | null) => (v === null ? 'Sin datos' : `${Math.round(v)} ms`)

/** Redondea hacia abajo: con un solo fallo, 99,99 % no puede leerse como 100 %. */
export function porcentaje(v: number | null): string {
  if (v === null) return 'Sin datos'
  return `${(Math.floor(v * 10000) / 100).toLocaleString('es-ES')} %`
}

const horaCorta = new Intl.DateTimeFormat('es-ES', { hour: '2-digit', minute: '2-digit' })
const diaYHora = new Intl.DateTimeFormat('es-ES', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export const hora = (iso: string) => horaCorta.format(new Date(iso))
export const fecha = (iso: string) => diaYHora.format(new Date(iso))
