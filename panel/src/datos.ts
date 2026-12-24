import { useEffect, useState } from 'react'

export type Tramo = { inicio: string; p95: number | null; fallos: number }

export type Monitor = {
  id: number
  nombre: string
  url: string
  cada: number
  ultimo_chequeo: string | null
  ultimo_ok: boolean | null
  latencia_ms: number | null
  p50: number | null
  p95: number | null
  disponible: number | null
  caido_desde: string | null
  motivo: string | null
  serie: Tramo[]
}

export type Caida = {
  id: number
  nombre: string
  inicio: string
  fin: string | null
  motivo: string
  avisos: number
  avisos_entregados: number
}

export type Panel = { ahora: string; monitores: Monitor[]; caidas: Caida[] }

const CADA = 3000

/** Pide el panel cada 3 segundos. Si falla, conserva lo último que se vio y lo indica. */
export function usePanel(): { panel: Panel | null; sinConexion: boolean } {
  const [panel, setPanel] = useState<Panel | null>(null)
  const [sinConexion, setSinConexion] = useState(false)

  useEffect(() => {
    const control = new AbortController()
    let id = 0
    async function pedir() {
      try {
        const respuesta = await fetch('/api/panel', { signal: control.signal })
        if (!respuesta.ok) throw new Error(`Código ${respuesta.status}`)
        setPanel(await respuesta.json())
        setSinConexion(false)
      } catch {
        if (control.signal.aborted) return
        setSinConexion(true)
      }
      // Se programa al terminar: si el servidor va lento, las peticiones no se amontonan.
      id = window.setTimeout(pedir, CADA)
    }
    pedir()
    return () => {
      control.abort()
      clearTimeout(id)
    }
  }, [])

  return { panel, sinConexion }
}
