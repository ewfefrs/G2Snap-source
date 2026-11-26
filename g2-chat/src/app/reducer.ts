import { initialInput, moveWheel, pressWheel } from '../input/wheel'
import { canRetry } from '../ai/errors'
import { type AppEvent, type AppState, type Effect } from './state'

export { initialState, MENU_ITEMS } from './state'

type R = { state: AppState; effects: Effect[] }

const none = (state: AppState): R => ({ state, effects: [] })
const go = (s: AppState, patch: Partial<AppState>, effects: Effect[] = []): R => ({
  state: { ...s, ...patch },
  effects,
})
const noError = (s: AppState): AppState => {
  const { error: _drop, ...rest } = s
  return rest
}

/**
 * Open the input screen without losing anything: typed text is kept as is; otherwise an
 * unanswered (orphan) question at the end of the history is popped back into the input.
 */
function openInput(s: AppState): R {
  const c = noError(s)
  if (s.input.text) return go(c, { screen: 'input' })
  const last = s.history[s.history.length - 1]
  if (last?.role === 'user') {
    return go(c, { screen: 'input', history: s.history.slice(0, -1), input: { text: last.content, mode: 'num', pos: 0 } }, [
      { type: 'save' },
    ])
  }
  return go(c, { screen: 'input', input: initialInput() })
}

function startSend(s: AppState, history: AppState['history'], save: boolean): R {
  const reqId = s.reqId + 1
  return {
    state: { ...noError(s), history, input: initialInput(), screen: 'waiting', reqId },
    effects: save ? [{ type: 'send', reqId }, { type: 'save' }] : [{ type: 'send', reqId }],
  }
}

export function reduce(s: AppState, e: AppEvent): R {
  if (e.type === 'restored') {
    if (s.screen === 'recording' || s.screen === 'transcribing') return go(s, { screen: 'input' }, [{ type: 'micCancel' }])
    // same reqId → same bridge id: the bridge returns its cached reply (or keeps working) instead of asking again
    if (s.screen === 'waiting') return go(s, {}, [{ type: 'send', reqId: s.reqId }])
    return none(s)
  }

  switch (s.screen) {
    case 'menu': {
      if (e.type === 'double') return go(s, {}, [{ type: 'exit' }])
      if (e.type !== 'tap') return none(s)
      if (e.index === 0) {
        return go(noError(s), { history: [], input: initialInput(), pages: [], page: 0, screen: 'input' }, [
          { type: 'newChat' },
          { type: 'save' },
        ])
      }
      if (e.index === 1) {
        const last = s.history[s.history.length - 1]
        if (!s.input.text && last?.role === 'assistant') return go(noError(s), { screen: 'answer' })
        return openInput({ ...s, pages: [], page: 0 })
      }
      return none(s)
    }

    case 'input': {
      const c = noError(s)
      if (e.type === 'down') return go(c, { input: moveWheel(s.input, 1) })
      if (e.type === 'up') return go(c, { input: moveWheel(s.input, -1) })
      if (e.type === 'double') return go(c, { screen: 'menu' })
      if (e.type === 'tap') {
        const r = pressWheel(s.input)
        if (r.action === 'send') {
          const last = s.history[s.history.length - 1]
          const base = last?.role === 'user' ? s.history.slice(0, -1) : s.history
          return startSend(c, [...base, { role: 'user', content: s.input.text.trim() }], true)
        }
        if (r.action === 'mic') return go(c, { input: r.state, screen: 'recording', voiceId: s.voiceId + 1 }, [{ type: 'micStart' }])
        return go(c, { input: r.state })
      }
      return none(s) // only gestures clear a shown error
    }

    case 'recording': {
      if (e.type === 'tap' || e.type === 'recFull') return go(s, { screen: 'transcribing' }, [{ type: 'micStop' }])
      if (e.type === 'double') return go(s, { screen: 'input' }, [{ type: 'micCancel' }])
      return none(s)
    }

    case 'transcribing': {
      if (e.type === 'double') return go(s, { screen: 'input' }, [{ type: 'micCancel' }])
      if ((e.type === 'heard' || e.type === 'voiceFail') && e.voiceId !== s.voiceId) return none(s)
      if (e.type === 'heard') {
        if (e.text === '') return go(s, { screen: 'input', error: { kind: 'silence' } })
        return go(noError(s), { screen: 'input', input: { ...s.input, text: s.input.text + e.text, pos: 0 } })
      }
      if (e.type === 'voiceFail') return go(s, { screen: 'input', error: { kind: e.kind, source: 'voice' } })
      return none(s)
    }

    case 'waiting': {
      if (e.type === 'double') {
        const last = s.history[s.history.length - 1]
        const orphan = last?.role === 'user'
        return go(
          s,
          {
            screen: 'input',
            history: orphan ? s.history.slice(0, -1) : s.history,
            input: { text: orphan ? last.content : '', mode: 'num', pos: 0 },
          },
          [{ type: 'abort' }, { type: 'save' }],
        )
      }
      if (e.type === 'reply' && e.reqId === s.reqId) {
        return go(
          s,
          {
            history: [...s.history, { role: 'assistant', content: e.text }],
            screen: 'answer',
            pages: e.pages,
            page: 0,
          },
          [{ type: 'save' }],
        )
      }
      if (e.type === 'fail' && e.reqId === s.reqId) {
        return go(s, {
          screen: 'answer',
          pages: [],
          page: 0,
          error: canRetry(e.kind) ? { kind: e.kind, retry: 'chat' } : { kind: e.kind },
        })
      }
      return none(s)
    }

    case 'answer': {
      if (e.type === 'down') return go(s, { page: Math.min(s.page + 1, Math.max(0, s.pages.length - 1)) })
      if (e.type === 'up') return go(s, { page: Math.max(s.page - 1, 0) })
      if (e.type === 'double') return go(s, { screen: 'menu' })
      if (e.type === 'tap') {
        if (s.error?.retry === 'chat') return startSend(s, s.history, false)
        return openInput(s)
      }
      return none(s)
    }
  }
}
