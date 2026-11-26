import { describe, it, expect } from 'vitest'
import { reduce } from './reducer'
import { initialState, MENU_ITEMS, type AppState, type AppEvent } from './state'
import { wheelItems } from '../input/wheel'

const base = (o: Partial<AppState> = {}): AppState => ({ ...initialState(), ...o })
const tap = (index?: number): AppEvent => ({ type: 'tap', index })
const posOf = (kind: string) => wheelItems('num').findIndex((i) => i.kind === kind)
const inp = (text: string, pos = 0) => ({ text, mode: 'num' as const, pos })

describe('menu', () => {
  it('tap 0 clears history -> input, new-chat to the bridge + save', () => {
    const { state, effects } = reduce(base({ history: [{ role: 'user', content: 'x' }] }), tap(0))
    expect(state.screen).toBe('input')
    expect(state.history).toEqual([])
    expect(effects).toEqual([{ type: 'newChat' }, { type: 'save' }])
  })
  it('tap 1 -> answer when last is assistant', () => {
    const { state } = reduce(base({ history: [{ role: 'user', content: 'q' }, { role: 'assistant', content: 'a' }], pages: ['a'] }), tap(1))
    expect(state.screen).toBe('answer')
    expect(state.pages).toEqual(['a'])
  })
  it('tap 1 -> input when history empty, typed input kept', () => {
    const { state } = reduce(base({ input: inp('zzz', 5) }), tap(1))
    expect(state.screen).toBe('input')
    expect(state.input).toEqual(inp('zzz', 5))
    expect(reduce(base(), tap(1)).state.input.text).toBe('')
  })
  it('menu has only «Новый чат» and «Продолжить»; tap 2 does nothing', () => {
    expect(MENU_ITEMS).toEqual(['Новый чат', 'Продолжить'])
    const st = base()
    expect(reduce(st, tap(2))).toEqual({ state: st, effects: [] })
  })
  it('double -> exit', () => {
    expect(reduce(base(), { type: 'double' }).effects).toEqual([{ type: 'exit' }])
  })
})

describe('input', () => {
  const s = () => base({ screen: 'input' })
  it('down/up move wheel', () => {
    const p = s().input.pos
    expect(reduce(s(), { type: 'down' }).state.input.pos).toBe(p + 1)
    expect(reduce(s(), { type: 'up' }).state.input.pos).toBe(p - 1)
  })
  it('tap on char appends', () => {
    expect(reduce(s(), tap()).state.input.text).toBe('1')
  })
  it('send: pushes trimmed user msg, resets input, waiting, send+save', () => {
    const st = s()
    const sent = { ...st, input: inp(' hi ', posOf('send')) }
    const before = JSON.stringify(sent)
    const r = reduce(sent, tap())
    expect(r.state.history).toEqual([{ role: 'user', content: 'hi' }])
    expect(r.state.input.text).toBe('')
    expect(r.state.screen).toBe('waiting')
    expect(r.state.reqId).toBe(1)
    expect(r.effects).toEqual([{ type: 'send', reqId: 1 }, { type: 'save' }])
    expect(JSON.stringify(sent)).toBe(before)
  })
  it('send drops orphan trailing user message', () => {
    const st: AppState = { ...s(), history: [{ role: 'user', content: 'old' }], input: inp('new', posOf('send')) }
    expect(reduce(st, tap()).state.history).toEqual([{ role: 'user', content: 'new' }])
  })
  it('two taps on send give one send effect', () => {
    const st: AppState = { ...s(), input: inp('hi', posOf('send')) }
    const a = reduce(st, tap())
    const b = reduce(a.state, tap())
    const all = [...a.effects, ...b.effects].filter((e) => e.type === 'send')
    expect(all).toHaveLength(1)
  })
  it('send on empty text does nothing', () => {
    const r = reduce({ ...s(), input: inp('  ', posOf('send')) }, tap())
    expect(r.state.screen).toBe('input')
    expect(r.effects).toEqual([])
  })
  it('mic -> recording, micStart', () => {
    const r = reduce({ ...s(), input: inp('', posOf('mic')) }, tap())
    expect(r.state.screen).toBe('recording')
    expect(r.effects).toEqual([{ type: 'micStart' }])
  })
  it('double -> menu', () => {
    expect(reduce(s(), { type: 'double' }).state.screen).toBe('menu')
  })
  it('error is cleared by next gesture', () => {
    const e = { kind: 'silence' as const }
    expect(reduce({ ...s(), error: e }, { type: 'down' }).state.error).toBeUndefined()
    expect(reduce({ ...s(), error: e }, tap()).state.error).toBeUndefined()
    expect(reduce({ ...s(), error: e }, { type: 'double' }).state.error).toBeUndefined()
  })
})

describe('recording', () => {
  const s = () => base({ screen: 'recording' })
  it('tap -> transcribing, micStop', () => {
    const r = reduce(s(), tap())
    expect(r.state.screen).toBe('transcribing')
    expect(r.effects).toEqual([{ type: 'micStop' }])
  })
  it('recFull -> transcribing, micStop', () => {
    const r = reduce(s(), { type: 'recFull' })
    expect(r.state.screen).toBe('transcribing')
    expect(r.effects).toEqual([{ type: 'micStop' }])
  })
  it('double -> input, micCancel', () => {
    const r = reduce(s(), { type: 'double' })
    expect(r.state.screen).toBe('input')
    expect(r.effects).toEqual([{ type: 'micCancel' }])
  })
})

describe('transcribing', () => {
  const s = () => base({ screen: 'transcribing', input: inp('ab', 7) })
  it('heard text appended, pos on send, input', () => {
    const r = reduce(s(), { type: 'heard', voiceId: 0, text: 'cd' })
    expect(r.state.screen).toBe('input')
    expect(r.state.input.text).toBe('abcd')
    expect(r.state.input.pos).toBe(0)
  })
  it('heard empty -> silence error', () => {
    const r = reduce(s(), { type: 'heard', voiceId: 0, text: '' })
    expect(r.state.screen).toBe('input')
    expect(r.state.error).toEqual({ kind: 'silence' })
  })
  it('voiceFail -> input with voice error', () => {
    const r = reduce(s(), { type: 'voiceFail', voiceId: 0, kind: 'network' })
    expect(r.state.screen).toBe('input')
    expect(r.state.error).toEqual({ kind: 'network', source: 'voice' })
  })
})

describe('waiting', () => {
  const s = () => base({ screen: 'waiting', reqId: 3, history: [{ role: 'user', content: 'q' }] })
  it('ignores up/down/tap', () => {
    for (const e of [{ type: 'up' }, { type: 'down' }, tap()] as AppEvent[]) {
      const r = reduce(s(), e)
      expect(r.state).toEqual(s())
      expect(r.effects).toEqual([])
    }
  })
  it('double -> input, pops user msg into input text, abort+save', () => {
    const r = reduce(s(), { type: 'double' })
    expect(r.state.screen).toBe('input')
    expect(r.state.history).toEqual([])
    expect(r.state.input).toEqual({ text: 'q', mode: 'num', pos: 0 })
    expect(r.effects).toEqual([{ type: 'abort' }, { type: 'save' }])
  })
  it('reply with current reqId -> answer', () => {
    const r = reduce(s(), { type: 'reply', reqId: 3, text: 'ans', pages: ['p1', 'p2'] })
    expect(r.state.screen).toBe('answer')
    expect(r.state.history[1]).toEqual({ role: 'assistant', content: 'ans' })
    expect(r.state.pages).toEqual(['p1', 'p2'])
    expect(r.state.page).toBe(0)
    expect(r.effects).toEqual([{ type: 'save' }])
  })
  it('stale reply/fail ignored', () => {
    expect(reduce(s(), { type: 'reply', reqId: 2, text: 'x', pages: ['x'] }).state).toEqual(s())
    expect(reduce(s(), { type: 'fail', reqId: 2, kind: 'network' }).state).toEqual(s())
  })
  it('reply after abort does not change screen', () => {
    const a = reduce(s(), { type: 'double' }).state
    const r = reduce(a, { type: 'reply', reqId: 3, text: 'late', pages: ['late'] })
    expect(r.state).toEqual(a)
  })
  it('fail network/timeout -> answer with retry', () => {
    for (const kind of ['network', 'timeout'] as const) {
      const r = reduce(s(), { type: 'fail', reqId: 3, kind })
      expect(r.state.screen).toBe('answer')
      expect(r.state.error).toEqual({ kind, retry: 'chat' })
    }
  })
  it('fail bad_key -> answer without retry', () => {
    const r = reduce(s(), { type: 'fail', reqId: 3, kind: 'bad_key' })
    expect(r.state.error).toEqual({ kind: 'bad_key' })
  })
  it('bridge kinds: timeout/locked/no_bridge retryable; others not', () => {
    for (const kind of ['timeout', 'locked', 'no_bridge'] as const) {
      expect(reduce(s(), { type: 'fail', reqId: 3, kind }).state.error).toEqual({ kind, retry: 'chat' })
    }
    for (const kind of ['no_service', 'no_app', 'ui_changed', 'busy'] as const) {
      expect(reduce(s(), { type: 'fail', reqId: 3, kind }).state.error).toEqual({ kind })
    }
  })
})

describe('answer', () => {
  const s = (o: Partial<AppState> = {}) => base({ screen: 'answer', pages: ['a', 'b', 'c'], page: 1, ...o })
  it('down/up change page within bounds', () => {
    expect(reduce(s(), { type: 'down' }).state.page).toBe(2)
    expect(reduce(s({ page: 2 }), { type: 'down' }).state.page).toBe(2)
    expect(reduce(s(), { type: 'up' }).state.page).toBe(0)
    expect(reduce(s({ page: 0 }), { type: 'up' }).state.page).toBe(0)
  })
  it('tap without retry -> input (empty when nothing typed)', () => {
    const r = reduce(s(), tap())
    expect(r.state.screen).toBe('input')
    expect(r.state.input.text).toBe('')
  })
  it('tap with retry -> waiting, reqId+1, send', () => {
    const r = reduce(s({ reqId: 4, error: { kind: 'network', retry: 'chat' } }), tap())
    expect(r.state.screen).toBe('waiting')
    expect(r.state.reqId).toBe(5)
    expect(r.state.error).toBeUndefined()
    expect(r.effects).toEqual([{ type: 'send', reqId: 5 }])
  })
  it('double -> menu', () => {
    expect(reduce(s(), { type: 'double' }).state.screen).toBe('menu')
  })
})

describe('restored', () => {
  it('from waiting -> keeps waiting and re-sends the same request (bridge answers from its cache)', () => {
    const r = reduce(base({ screen: 'waiting', reqId: 4 }), { type: 'restored' })
    expect(r.state.screen).toBe('waiting')
    expect(r.state.reqId).toBe(4)
    expect(r.effects).toEqual([{ type: 'send', reqId: 4 }])
  })
  it('from recording/transcribing -> input, micCancel', () => {
    for (const screen of ['recording', 'transcribing'] as const) {
      const r = reduce(base({ screen }), { type: 'restored' })
      expect(r.state.screen).toBe('input')
      expect(r.effects).toEqual([{ type: 'micCancel' }])
    }
  })
  it('other screens unchanged', () => {
    const st = base({ screen: 'menu' })
    expect(reduce(st, { type: 'restored' })).toEqual({ state: st, effects: [] })
  })
})

describe('final-review fixes', () => {
  const q = (content: string) => ({ role: 'user' as const, content })
  const a = (content: string) => ({ role: 'assistant' as const, content })

  // finding 2: typed input survives the menu round-trip
  it('menu «Продолжить» keeps typed input and goes to input', () => {
    const st = base({ input: inp('12+3', 4), history: [q('q'), a('a')] })
    const { state } = reduce(st, tap(1))
    expect(state.screen).toBe('input')
    expect(state.input).toEqual(inp('12+3', 4))
  })
  it('input -> double -> menu -> «Продолжить» round-trip keeps text', () => {
    const typed = reduce(base({ screen: 'input', input: inp('abc', 2) }), { type: 'double' }).state
    const back = reduce(typed, tap(1)).state
    expect(back.screen).toBe('input')
    expect(back.input.text).toBe('abc')
  })
  it('answer tap keeps typed input', () => {
    const r = reduce(base({ screen: 'answer', pages: ['a'], history: [q('q'), a('a')], input: inp('typed', 3) }), tap())
    expect(r.state.screen).toBe('input')
    expect(r.state.input).toEqual(inp('typed', 3))
  })
  it('«Новый чат» still resets input', () => {
    expect(reduce(base({ input: inp('abc', 2) }), tap(0)).state.input.text).toBe('')
  })

  // finding 3: orphan question is popped back into the input
  it('answer tap after a non-retryable error pops the orphan question', () => {
    const st = base({ screen: 'answer', history: [q('old'), a('ans'), q('2+2')], error: { kind: 'bad_key' } })
    const r = reduce(st, tap())
    expect(r.state.screen).toBe('input')
    expect(r.state.history).toEqual([q('old'), a('ans')])
    expect(r.state.input).toEqual({ text: '2+2', mode: 'num', pos: 0 })
    expect(r.state.error).toBeUndefined()
    expect(r.effects).toEqual([{ type: 'save' }])
  })
  it('menu «Продолжить» with an orphan question pops it', () => {
    const r = reduce(base({ history: [q('2+2')] }), tap(1))
    expect(r.state.screen).toBe('input')
    expect(r.state.history).toEqual([])
    expect(r.state.input).toEqual({ text: '2+2', mode: 'num', pos: 0 })
    expect(r.effects).toEqual([{ type: 'save' }])
  })
  it('rate_limit is retryable', () => {
    const st = base({ screen: 'waiting', reqId: 3, history: [q('q')] })
    expect(reduce(st, { type: 'fail', reqId: 3, kind: 'rate_limit' }).state.error).toEqual({ kind: 'rate_limit', retry: 'chat' })
  })

  // finding 4: «Распознаю…» can be cancelled; stale voice results are ignored
  it('mic start bumps voiceId', () => {
    const r = reduce(base({ screen: 'input', input: inp('', posOf('mic')), voiceId: 4 }), tap())
    expect(r.state.voiceId).toBe(5)
  })
  it('double on transcribing -> input, micCancel', () => {
    const r = reduce(base({ screen: 'transcribing', input: inp('ab', 7) }), { type: 'double' })
    expect(r.state.screen).toBe('input')
    expect(r.state.input.text).toBe('ab')
    expect(r.effects).toEqual([{ type: 'micCancel' }])
  })
  it('heard / voiceFail with a stale voiceId are ignored', () => {
    const st = base({ screen: 'transcribing', voiceId: 2, input: inp('ab', 7) })
    expect(reduce(st, { type: 'heard', voiceId: 1, text: 'x' })).toEqual({ state: st, effects: [] })
    expect(reduce(st, { type: 'voiceFail', voiceId: 1, kind: 'network' })).toEqual({ state: st, effects: [] })
  })
  it('late heard after cancel does not touch input', () => {
    const cancelled = reduce(base({ screen: 'transcribing', voiceId: 2, input: inp('ab', 7) }), { type: 'double' }).state
    expect(reduce(cancelled, { type: 'heard', voiceId: 2, text: 'late' }).state).toEqual(cancelled)
  })

  // finding 8: only gestures clear an error shown on input
  it('stale reply/fail/heard/voiceFail keep the input error', () => {
    const st = base({ screen: 'input', error: { kind: 'silence' }, reqId: 2, voiceId: 1 })
    const evs: AppEvent[] = [
      { type: 'reply', reqId: 1, text: 'x', pages: ['x'] },
      { type: 'fail', reqId: 1, kind: 'network' },
      { type: 'heard', voiceId: 1, text: 'x' },
      { type: 'voiceFail', voiceId: 1, kind: 'network' },
      { type: 'recFull' },
    ]
    for (const e of evs) expect(reduce(st, e).state.error).toEqual({ kind: 'silence' })
  })
})
