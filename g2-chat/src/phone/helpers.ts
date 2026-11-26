import { errorText, type ChatErrorKind, type ChatMsg } from '../ai/errors'
import type { BridgeStatus } from '../ai/bridge'
import { PcmRecorder } from '../voice/recorder'

export function formatChat(history: ChatMsg[]): { label: string; text: string }[] {
  return history.map((m) => ({ label: m.role === 'user' ? 'Вы' : 'ИИ', text: m.content }))
}

/** Result line for the Groq key «Проверить»: null kind = success. */
export function checkMessage(kind: ChatErrorKind | null): string {
  if (kind === null) return '✓ Работает'
  return errorText(kind)
}

/** Bridge block on the phone page. */
export function bridgeStatusText(s: BridgeStatus): string {
  return s === 'connected' ? 'Мост G2 Bridge: подключён' : 'Мост G2 Bridge: нет связи'
}

/** Status line for «Сохранить»: «Сохранено» only when the save really went through. */
export async function saveStatus(save: () => Promise<void>): Promise<string> {
  try {
    await save()
    return 'Сохранено'
  } catch {
    return 'Не удалось сохранить'
  }
}

/** One second of 16 kHz mono silence, for probing the Groq key. */
export function silentWav(): Blob {
  const r = new PcmRecorder()
  r.push(new Uint8Array(32000))
  return r.toWav()
}
