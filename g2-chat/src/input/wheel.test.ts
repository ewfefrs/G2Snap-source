import { describe, it, expect } from 'vitest'
import {
  wheelItems, moveWheel, pressWheel, renderWheel, initialInput, GLYPHS,
  type InputState, type WheelItem,
} from './wheel'

const idx = (mode: 'num' | 'abc', pred: (i: WheelItem) => boolean) => wheelItems(mode).findIndex(pred)
const charIdx = (mode: 'num' | 'abc', ch: string) => idx(mode, (i) => i.kind === 'char' && i.ch === ch)
const cur = (s: InputState) => wheelItems(s.mode)[s.pos]

describe('wheel items', () => {
  it('num order', () => {
    const labels = wheelItems('num').map((i) => (i.kind === 'char' ? i.ch : i.kind === 'mode' ? `mode:${i.to}` : i.kind))
    expect(labels).toEqual(['send', 'mic', 'del', '0', '1', '2', '3', '4', '5', '6', '7', '8', '9',
      '+', '−', '×', '÷', '=', '(', ')', '.', '^', '√', '%', 'x', ' ', '?', 'mode:abc'])
  })
  it('abc order', () => {
    const items = wheelItems('abc')
    expect(items.slice(0, 3).map((i) => i.kind)).toEqual(['send', 'mic', 'del'])
    const chars = items.slice(3, -1).map((i) => (i as { ch: string }).ch).join('')
    expect(chars).toBe('абвгдеёжзийклмнопрстуфхцчшщъыьэюя abcdefghijklmnopqrstuvwxyz')
    expect(items[items.length - 1]).toEqual({ kind: 'mode', to: 'num' })
  })
})

describe('wheel navigation', () => {
  it('initial is "1"', () => {
    expect(cur(initialInput())).toEqual({ kind: 'char', ch: '1' })
    expect(initialInput().text).toBe('')
  })
  it('wraps both directions', () => {
    const n = wheelItems('num').length
    expect(moveWheel({ text: '', mode: 'num', pos: n - 1 }, 1).pos).toBe(0)
    expect(moveWheel({ text: '', mode: 'num', pos: 0 }, -1).pos).toBe(n - 1)
  })
})

describe('wheel press', () => {
  const at = (mode: 'num' | 'abc', kind: string, text = ''): InputState =>
    ({ text, mode, pos: idx(mode, (i) => i.kind === kind) })

  it('del removes last char, safe on empty', () => {
    expect(pressWheel(at('num', 'del', 'ab')).state.text).toBe('a')
    expect(pressWheel(at('num', 'del', '')).state.text).toBe('')
  })
  it('send: no action when empty, action when text', () => {
    expect(pressWheel(at('num', 'send', '')).action).toBeUndefined()
    expect(pressWheel(at('num', 'send', '2+2')).action).toBe('send')
  })
  it('mic', () => {
    const r = pressWheel(at('num', 'mic', 'x'))
    expect(r.action).toBe('mic')
    expect(r.state.text).toBe('x')
  })
  it('mode switches', () => {
    const toAbc = pressWheel(at('num', 'mode', 'q')).state
    expect(toAbc.mode).toBe('abc')
    expect(toAbc.text).toBe('q')
    expect(cur(toAbc)).toEqual({ kind: 'char', ch: 'а' })
    const back = pressWheel(at('abc', 'mode')).state
    expect(back.mode).toBe('num')
    expect(cur(back)).toEqual({ kind: 'char', ch: '1' })
  })
  it('char insert keeps pos; space and minus insert real chars', () => {
    const s = initialInput()
    const r = pressWheel(s).state
    expect(r.text).toBe('1')
    expect(r.pos).toBe(s.pos)
    expect(pressWheel({ text: 'a', mode: 'num', pos: charIdx('num', ' ') }).state.text).toBe('a ')
    expect(pressWheel({ text: '', mode: 'num', pos: charIdx('num', '−') }).state.text).toBe('\u2212')
  })
})

describe('typing 125×48', () => {
  it('works with shortest-direction moves', () => {
    let s = initialInput()
    let gestures = 0
    for (const ch of '125×48') {
      const n = wheelItems(s.mode).length
      const target = charIdx(s.mode, ch)
      const fwd = (target - s.pos + n) % n
      const dir: 1 | -1 = fwd <= n - fwd ? 1 : -1
      const steps = Math.min(fwd, n - fwd)
      for (let k = 0; k < steps; k++) { s = moveWheel(s, dir); gestures++ }
      s = pressWheel(s).state
      gestures++
    }
    expect(s.text).toBe('125×48')
    // Spec asked for <= 20, but with the mandated item order the minimum is 29
    // (6 presses + 23 moves); see task report. Guard against regressions.
    expect(gestures).toBeLessThanOrEqual(29)
  })
})

describe('renderWheel', () => {
  it('brackets current item, respects window, uses display labels', () => {
    const s = initialInput()
    const out = renderWheel(s)
    expect(out).toContain('[1]')
    expect(out.match(/\[/g)!.length).toBe(1)
    const parts = out.trim().split(/\s+/)
    expect(parts.length).toBeLessThanOrEqual(9)
    expect(renderWheel(s, 5).trim().split(/\s+/).length).toBeLessThanOrEqual(5)
  })
  it('never emits blank glyphs', () => {
    expect(renderWheel({ text: '', mode: 'num', pos: 0 })).toContain('[OK]')
    expect(renderWheel({ text: '', mode: 'num', pos: 1 })).toContain('[Голос]')
    expect(renderWheel({ text: '', mode: 'num', pos: 2 })).toContain('[<-]')
    expect(renderWheel({ text: '', mode: 'num', pos: charIdx('num', ' ') })).toContain('[_]')
    expect(renderWheel({ text: '', mode: 'num', pos: wheelItems('num').length - 1 })).toContain('[abc]')
    expect(renderWheel({ text: '', mode: 'abc', pos: wheelItems('abc').length - 1 })).toContain('[123]')
    for (const bad of ['⌫', '⏎', '🎤', '␣', '✓']) {
      for (const mode of ['num', 'abc'] as const)
        for (let pos = 0; pos < wheelItems(mode).length; pos++)
          expect(renderWheel({ text: '', mode, pos })).not.toContain(bad)
    }
  })
  it('GLYPHS exported', () => {
    expect(GLYPHS.send).toBe('OK')
  })
})
