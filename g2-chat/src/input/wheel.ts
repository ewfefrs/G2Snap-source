export type WheelMode = 'num' | 'abc'
export type WheelItem =
  | { kind: 'char'; ch: string }
  | { kind: 'send' }
  | { kind: 'mic' }
  | { kind: 'del' }
  | { kind: 'mode'; to: WheelMode }
export interface InputState { text: string; mode: WheelMode; pos: number }
export type WheelResult = { state: InputState; action?: 'send' | 'mic' }

/** Display labels (glasses font lacks glyphs for ⌫ ⏎ 🎤 ␣ ✓). Inserted text is unaffected. */
export const GLYPHS: Record<string, string> = {
  send: 'OK',
  mic: 'Голос',
  del: '<-',
  ' ': '_',
  'mode:abc': 'abc',
  'mode:num': '123',
}

const chars = (s: string): WheelItem[] => [...s].map((ch) => ({ kind: 'char', ch }))
const HEAD: WheelItem[] = [{ kind: 'send' }, { kind: 'mic' }, { kind: 'del' }]

const NUM: WheelItem[] = [
  ...HEAD,
  ...chars('0123456789+−×÷=().^√%x'),
  { kind: 'char', ch: ' ' },
  { kind: 'char', ch: '?' },
  { kind: 'mode', to: 'abc' },
]
const ABC: WheelItem[] = [
  ...HEAD,
  ...chars('абвгдеёжзийклмнопрстуфхцчшщъыьэюя'),
  { kind: 'char', ch: ' ' },
  ...chars('abcdefghijklmnopqrstuvwxyz'),
  { kind: 'mode', to: 'num' },
]

export function wheelItems(mode: WheelMode): WheelItem[] {
  return mode === 'num' ? NUM : ABC
}

const indexOfChar = (mode: WheelMode, ch: string) =>
  wheelItems(mode).findIndex((i) => i.kind === 'char' && i.ch === ch)

export function initialInput(): InputState {
  return { text: '', mode: 'num', pos: indexOfChar('num', '1') }
}

export function moveWheel(s: InputState, dir: 1 | -1): InputState {
  const n = wheelItems(s.mode).length
  return { ...s, pos: (s.pos + dir + n) % n }
}

export function pressWheel(s: InputState): WheelResult {
  const item = wheelItems(s.mode)[s.pos]
  switch (item.kind) {
    case 'char':
      return { state: { ...s, text: s.text + item.ch } }
    case 'del':
      return { state: { ...s, text: s.text.slice(0, -1) } }
    case 'send':
      return s.text.trim() === '' ? { state: s } : { state: s, action: 'send' }
    case 'mic':
      return { state: s, action: 'mic' }
    case 'mode':
      return { state: { ...s, mode: item.to, pos: indexOfChar(item.to, item.to === 'abc' ? 'а' : '1') } }
  }
}

function label(item: WheelItem): string {
  switch (item.kind) {
    case 'char': return GLYPHS[item.ch] ?? item.ch
    case 'mode': return GLYPHS[`mode:${item.to}`]
    default: return GLYPHS[item.kind]
  }
}

export function renderWheel(s: InputState, window = 9): string {
  const items = wheelItems(s.mode)
  const n = items.length
  const count = Math.min(window, n)
  const before = Math.floor((count - 1) / 2)
  const parts: string[] = []
  for (let k = -before; k < count - before; k++) {
    const i = (s.pos + k + n * 2) % n
    parts.push(k === 0 ? `[${label(items[i])}]` : label(items[i]))
  }
  return parts.join(' ')
}
