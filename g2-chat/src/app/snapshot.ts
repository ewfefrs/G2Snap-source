import { wheelItems } from '../input/wheel'
import { CHAT_ERROR_KINDS, type ChatMsg } from '../ai/errors'
import type { AppError, AppState, Screen } from './state'

const SCREENS: Screen[] = ['menu', 'input', 'recording', 'transcribing', 'waiting', 'answer']
const ERROR_KINDS: AppError['kind'][] = [...CHAT_ERROR_KINDS, 'silence']

/** Plain JSON copy of the state for the host's background hand-off. Keys are never part of it. */
export function toSnapshot(s: AppState): Record<string, unknown> {
  return {
    screen: s.screen,
    history: s.history.map((m) => ({ ...m })),
    input: { ...s.input },
    pages: [...s.pages],
    page: s.page,
    reqId: s.reqId,
    voiceId: s.voiceId,
    ...(s.error ? { error: { ...s.error } } : {}),
  }
}

const isMsg = (m: unknown): m is ChatMsg =>
  !!m && typeof m === 'object' && ((m as ChatMsg).role === 'user' || (m as ChatMsg).role === 'assistant') && typeof (m as ChatMsg).content === 'string'

/** Merge a restored snapshot into `cur`, accepting only well-formed fields. Unknown screen → 'menu'. */
export function fromSnapshot(cur: AppState, saved: Record<string, unknown>): AppState {
  const s = saved ?? {}
  const screen: Screen =
    s.screen === undefined ? cur.screen : SCREENS.includes(s.screen as Screen) ? (s.screen as Screen) : 'menu'
  const history = Array.isArray(s.history) && s.history.every(isMsg) ? (s.history as ChatMsg[]) : cur.history
  const pages = Array.isArray(s.pages) && s.pages.every((p) => typeof p === 'string') ? (s.pages as string[]) : cur.pages
  const page = Number.isInteger(s.page) && (s.page as number) >= 0 ? Math.min(s.page as number, Math.max(0, pages.length - 1)) : 0
  const reqId = Number.isInteger(s.reqId) ? (s.reqId as number) : cur.reqId
  const voiceId = Number.isInteger(s.voiceId) && (s.voiceId as number) >= 0 ? (s.voiceId as number) : cur.voiceId
  const inp = s.input as AppState['input'] | undefined
  const input =
    inp && typeof inp.text === 'string' && (inp.mode === 'num' || inp.mode === 'abc') && Number.isInteger(inp.pos) && inp.pos >= 0 && inp.pos < wheelItems(inp.mode).length ? { ...inp } : cur.input
  const err = s.error as AppError | undefined
  const out: AppState = { screen, history, input, pages, page, reqId, voiceId }
  // unknown kinds are dropped: rendering would have no text for them
  if (err && typeof err === 'object' && ERROR_KINDS.includes(err.kind)) {
    out.error = { kind: err.kind, ...(err.retry === 'chat' ? { retry: 'chat' as const } : {}), ...(err.source === 'voice' ? { source: 'voice' as const } : {}) }
  }
  return out
}
