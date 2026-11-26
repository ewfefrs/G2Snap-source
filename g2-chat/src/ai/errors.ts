export interface ChatMsg { role: 'user' | 'assistant'; content: string }

/** Errors reported by (or about) the G2 Bridge app on the phone. */
export type BridgeErrorKind = 'no_bridge' | 'no_service' | 'no_app' | 'ui_changed' | 'timeout' | 'locked' | 'busy';
export const BRIDGE_ERROR_KINDS: BridgeErrorKind[] = ['no_bridge', 'no_service', 'no_app', 'ui_changed', 'timeout', 'locked', 'busy'];

/** Bridge kinds plus the ones the Groq voice client uses ('no_key' | 'bad_key' | 'rate_limit' | 'network' | 'timeout'). */
export type ChatErrorKind = BridgeErrorKind | 'no_key' | 'bad_key' | 'rate_limit' | 'network';
export const CHAT_ERROR_KINDS: ChatErrorKind[] = [...BRIDGE_ERROR_KINDS, 'no_key', 'bad_key', 'rate_limit', 'network'];

export class ChatError extends Error {
  kind: ChatErrorKind;
  constructor(kind: ChatErrorKind) {
    super(kind);
    this.name = 'ChatError';
    this.kind = kind;
    Object.setPrototypeOf(this, ChatError.prototype);
  }
}

const ERROR_TEXTS: Record<ChatErrorKind, string> = {
  no_bridge: 'Открой G2 Bridge на телефоне',
  no_service: 'Включи G2 Bridge в Спец. возможностях',
  no_app: 'ChatGPT не найден на телефоне',
  ui_changed: 'Интерфейс ChatGPT изменился',
  timeout: 'ChatGPT долго отвечает, тап — повторить',
  locked: 'Разблокируй телефон, тап — повторить',
  busy: 'Подожди, ChatGPT ещё отвечает',
  no_key: 'Нет ключа — открой настройки на телефоне',
  bad_key: 'Неверный ключ Groq',
  rate_limit: 'Лимит запросов Groq, подожди',
  network: 'Нет сети, тап — повторить',
};

export function errorText(kind: ChatErrorKind): string {
  return ERROR_TEXTS[kind];
}

/** Chat failures a tap on the error screen may retry. */
export function canRetry(kind: string): boolean {
  return kind === 'timeout' || kind === 'locked' || kind === 'no_bridge' || kind === 'network' || kind === 'rate_limit';
}
