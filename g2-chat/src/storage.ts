import type { ChatMsg } from './ai/errors'

/** Only the Groq key (voice) is left; old records may still carry `orKey`/`model` — they are ignored. */
export interface Keys { groqKey: string }

/** The part of EvenAppBridge used for persistence (SDK storage is the only reliable one in the host WebView). */
export interface KV {
  getLocalStorage(key: string): Promise<string>
  setLocalStorage(key: string, value: string): Promise<boolean>
}

// Keys live in their own record, written only by the phone settings page.
// The glasses side writes the chat only, so a failed read can never wipe the keys.
const SETTINGS_KEY = 'g2chat.settings'
const CHAT_KEY = 'g2chat.chat'
const MAX_SAVED = 20

const str = (x: unknown) => (typeof x === 'string' ? x.trim() : '')

/** Throws on a bridge failure or corrupt JSON; undefined when the key is absent. */
async function readJsonStrict(bridge: KV, key: string): Promise<unknown> {
  const raw = await bridge.getLocalStorage(key)
  return raw ? JSON.parse(raw) : undefined
}

/** The host reports a refused write as `false`, not a rejection — surface it. Never includes the value. */
async function write(bridge: KV, key: string, value: string): Promise<void> {
  if ((await bridge.setLocalStorage(key, value)) === false) throw new Error(`storage write refused: ${key}`)
}

async function readJson(bridge: KV, key: string): Promise<unknown> {
  try {
    return await readJsonStrict(bridge, key)
  } catch {
    return undefined
  }
}

/** Strict key read: throws when storage can't be read, so callers can keep what they had. */
export async function loadKeys(bridge: KV): Promise<Keys> {
  const v = (await readJsonStrict(bridge, SETTINGS_KEY)) as Partial<Keys> | undefined
  return { groqKey: str(v?.groqKey) }
}

/** Fresh keys from storage, or `prev` unchanged if the read fails. */
export async function refreshKeys(bridge: KV, prev: Keys): Promise<Keys> {
  try {
    return await loadKeys(bridge)
  } catch {
    return { groqKey: prev.groqKey }
  }
}

/** Lenient read for startup: empty key when storage can't be read. */
export async function loadSettings(bridge: KV): Promise<Keys> {
  const v = (await readJson(bridge, SETTINGS_KEY)) as Partial<Keys> | undefined
  return { groqKey: str(v?.groqKey) }
}

/** Phone settings page: writes the key record only. */
export async function saveKeys(bridge: KV, k: Keys): Promise<void> {
  await write(bridge, SETTINGS_KEY, JSON.stringify({ groqKey: k.groqKey }))
}

export async function loadChat(bridge: KV): Promise<ChatMsg[]> {
  const v = await readJson(bridge, CHAT_KEY)
  if (!Array.isArray(v)) return []
  return v.filter(
    (m): m is ChatMsg =>
      !!m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string',
  )
}

export async function saveChat(bridge: KV, h: ChatMsg[]): Promise<void> {
  await write(bridge, CHAT_KEY, JSON.stringify(h.slice(-MAX_SAVED)))
}
