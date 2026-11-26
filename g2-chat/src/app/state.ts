import { initialInput, type InputState } from '../input/wheel'
import type { ChatErrorKind, ChatMsg } from '../ai/errors'

export type Screen = 'menu' | 'input' | 'recording' | 'transcribing' | 'waiting' | 'answer'

export interface AppError {
  kind: ChatErrorKind | 'silence'
  retry?: 'chat'
  source?: 'voice'
}

export interface AppState {
  screen: Screen
  history: ChatMsg[]
  input: InputState
  pages: string[]
  page: number
  error?: AppError
  reqId: number
  /** Bumped on every mic start; voice results carrying an older id are ignored. */
  voiceId: number
}

export type Gesture = { type: 'up' } | { type: 'down' } | { type: 'tap'; index?: number } | { type: 'double' }

export type AppEvent =
  | Gesture
  | { type: 'reply'; reqId: number; text: string; pages: string[] }
  | { type: 'fail'; reqId: number; kind: ChatErrorKind }
  | { type: 'heard'; voiceId: number; text: string }
  | { type: 'voiceFail'; voiceId: number; kind: ChatErrorKind }
  | { type: 'recFull' }
  | { type: 'restored' }

export type Effect =
  | { type: 'send'; reqId: number }
  | { type: 'micStart' }
  | { type: 'micStop' }
  | { type: 'micCancel' }
  | { type: 'abort' }
  | { type: 'exit' }
  | { type: 'save' }
  /** «Новый чат»: ask the bridge to open a new ChatGPT chat (fire-and-forget). */
  | { type: 'newChat' }

export const MENU_ITEMS = ['Новый чат', 'Продолжить']

export function initialState(): AppState {
  return { screen: 'menu', history: [], input: initialInput(), pages: [], page: 0, reqId: 0, voiceId: 0 }
}
