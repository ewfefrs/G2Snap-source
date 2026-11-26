/**
 * Background state hand-off (host "headless WebView migration").
 *
 * The host snapshots `window.__getStateSnapshot()` before backgrounding and replays it into the
 * next WebView with `window.__restoreState(snapshot)`. SDK 0.0.16 does not export
 * `setBackgroundState` / `onBackgroundRestore`, so this module provides the same API on top of
 * those window hooks.
 */
type Json = Record<string, unknown>

const exporters = new Map<string, () => Json>()
const restorers = new Map<string, (saved: Json) => void>()
const pending = new Map<string, Json>()

declare global {
  interface Window {
    __getStateSnapshot?: () => string
    __restoreState?: (snapshot: unknown) => void
  }
}

function install() {
  if (typeof window === 'undefined') return
  const prevGet = window.__getStateSnapshot
  const prevRestore = window.__restoreState
  window.__getStateSnapshot = () => {
    const out: Json = prevGet ? safeParse(prevGet()) : {}
    for (const [k, f] of exporters) {
      try { out[k] = f() } catch { /* skip broken exporter */ }
    }
    return JSON.stringify(out)
  }
  window.__restoreState = (snapshot: unknown) => {
    prevRestore?.(snapshot)
    const data = typeof snapshot === 'string' ? safeParse(snapshot) : ((snapshot ?? {}) as Json)
    for (const [k, v] of Object.entries(data)) {
      if (!v || typeof v !== 'object') continue
      const r = restorers.get(k)
      if (r) r(v as Json)
      else pending.set(k, v as Json)
    }
  }
}

function safeParse(s: string): Json {
  try {
    const v = JSON.parse(s)
    return v && typeof v === 'object' ? v : {}
  } catch {
    return {}
  }
}

let installed = false

export function setBackgroundState(key: string, exporter: () => Json): void {
  if (!installed) { install(); installed = true }
  exporters.set(key, exporter)
}

export function onBackgroundRestore(key: string, restorer: (saved: Json) => void): void {
  if (!installed) { install(); installed = true }
  restorers.set(key, restorer)
  const p = pending.get(key)
  if (p) { pending.delete(key); restorer(p) }
}
