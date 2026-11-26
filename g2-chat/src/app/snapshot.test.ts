import { describe, it, expect } from 'vitest'
import { toSnapshot, fromSnapshot } from './snapshot'
import { initialState, type AppState } from './state'

const base = (o: Partial<AppState> = {}): AppState => ({ ...initialState(), ...o })

describe('snapshot', () => {
  it('round-trips through JSON', () => {
    const s = base({ screen: 'answer', history: [{ role: 'user', content: 'q' }, { role: 'assistant', content: 'a' }], pages: ['a'], page: 0, reqId: 3 })
    const back = fromSnapshot(initialState(), JSON.parse(JSON.stringify(toSnapshot(s))))
    expect(back).toEqual(s)
  })

  it('invalid restored screen falls back to menu', () => {
    expect(fromSnapshot(base({ screen: 'input' }), { screen: 'bogus' }).screen).toBe('menu')
    expect(fromSnapshot(base({ screen: 'input' }), { screen: 42 }).screen).toBe('menu')
  })

  it('missing screen keeps the current one', () => {
    expect(fromSnapshot(base({ screen: 'answer' }), {}).screen).toBe('answer')
  })

  it('the removed models screen restores as menu; an old model field is ignored', () => {
    const r = fromSnapshot(base({ screen: 'input' }), { screen: 'models', model: 'google/gemma-4-31b-it:free' })
    expect(r.screen).toBe('menu')
    expect('model' in r).toBe(false)
  })

  it('drops invalid fields', () => {
    const cur = base()
    const r = fromSnapshot(cur, { history: 'x', pages: [1, 2], page: -3, reqId: 'z', input: { text: 5 }, error: 'bad' })
    expect(r.history).toEqual(cur.history)
    expect(r.pages).toEqual(cur.pages)
    expect(r.page).toBe(0)
    expect(r.reqId).toBe(cur.reqId)
    expect(r.input).toEqual(cur.input)
    expect(r.error).toBeUndefined()
  })

  it('snapshot holds no key fields', () => {
    expect(Object.keys(toSnapshot(base())).some((k) => /key/i.test(k))).toBe(false)
  })
})

describe('snapshot validation (final review)', () => {
  it('drops an error with an unknown kind', () => {
    expect(fromSnapshot(base(), { error: { kind: 'bogus' } }).error).toBeUndefined()
  })
  it('keeps known error kinds and only valid retry/source', () => {
    expect(fromSnapshot(base(), { error: { kind: 'silence' } }).error).toEqual({ kind: 'silence' })
    expect(fromSnapshot(base(), { error: { kind: 'network', retry: 'chat' } }).error).toEqual({ kind: 'network', retry: 'chat' })
    expect(fromSnapshot(base(), { error: { kind: 'no_bridge', retry: 'chat' } }).error).toEqual({ kind: 'no_bridge', retry: 'chat' })
    expect(fromSnapshot(base(), { error: { kind: 'ui_changed' } }).error).toEqual({ kind: 'ui_changed' })
    expect(fromSnapshot(base(), { error: { kind: 'model_unavailable' } }).error).toBeUndefined()
    expect(fromSnapshot(base(), { error: { kind: 'no_key', source: 'voice', retry: 'x', extra: 1 } }).error).toEqual({ kind: 'no_key', source: 'voice' })
  })
  it('round-trips voiceId and rejects bad values', () => {
    const s = base({ voiceId: 7 })
    expect(fromSnapshot(initialState(), JSON.parse(JSON.stringify(toSnapshot(s)))).voiceId).toBe(7)
    expect(fromSnapshot(base({ voiceId: 3 }), { voiceId: 'x' }).voiceId).toBe(3)
    expect(fromSnapshot(base({ voiceId: 3 }), { voiceId: -1 }).voiceId).toBe(3)
  })
})
