import './settings.css'
import { ChatError, type ChatErrorKind, type ChatMsg } from '../ai/errors'
import type { BridgeStatus } from '../ai/bridge'
import { transcribe } from '../voice/groq'
import { loadKeys, saveKeys, type KV } from '../storage'
import { formatChat, checkMessage, silentWav, saveStatus, bridgeStatusText } from './helpers'

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Record<string, string> = {},
  ...kids: (Node | string)[]
): HTMLElementTagNameMap[K] {
  const n = document.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v)
  n.append(...kids)
  return n
}

const kindOf = (e: unknown): ChatErrorKind => (e instanceof ChatError ? e.kind : 'network')

/**
 * Phone settings page: G2 Bridge status, the Groq key (voice) and the current chat.
 * The key is saved only by the explicit «Сохранить» button (and never when the initial strict
 * read failed). `getState` and `bridgeStatus` are polled every 2 s.
 */
export function mountSettings(
  root: HTMLElement,
  bridge: KV,
  getState: () => { history: ChatMsg[] } = () => ({ history: [] }),
  bridgeStatus: () => BridgeStatus = () => 'down',
): void {
  let keysLoaded = false

  const status = el('p', { class: 'status', role: 'status' })
  const bridgeLine = el('p', { class: 'result', role: 'status' })
  const groqInput = el('input', { type: 'password', autocomplete: 'off', spellcheck: 'false', id: 'groq-key' })
  const groqResult = el('span', { class: 'result', role: 'status' })
  const saveBtn = el('button', { type: 'button', class: 'primary' }, 'Сохранить')
  const retryBtn = el('button', { type: 'button', hidden: '' }, 'Повторить чтение')
  const chatBox = el('div', { class: 'chat' })
  const groqCheck = el('button', { type: 'button' }, 'Проверить')

  const field = (label: string, input: HTMLInputElement, link: string, check: HTMLButtonElement, result: HTMLElement) => {
    const show = el('button', { type: 'button', class: 'ghost', 'aria-label': 'Показать ключ' }, 'Показать')
    show.addEventListener('click', () => {
      const hidden = input.type === 'password'
      input.type = hidden ? 'text' : 'password'
      show.textContent = hidden ? 'Скрыть' : 'Показать'
    })
    const a = el('a', { href: link, target: '_blank', rel: 'noopener noreferrer' }, 'Где взять')
    return el('section', {},
      el('label', { for: input.id }, label),
      el('div', { class: 'row' }, input, show),
      el('div', { class: 'row' }, check, a, result),
    )
  }

  groqCheck.addEventListener('click', async () => {
    groqCheck.disabled = true
    groqResult.textContent = 'Проверяю…'
    groqResult.className = 'result'
    let kind: ChatErrorKind | null = null
    try {
      await transcribe({ key: groqInput.value.trim(), wav: silentWav() })
    } catch (e) {
      kind = kindOf(e)
    }
    groqResult.textContent = checkMessage(kind)
    groqResult.className = kind === null ? 'result ok' : 'result err'
    groqCheck.disabled = false
  })

  saveBtn.addEventListener('click', async () => {
    if (!keysLoaded) return
    saveBtn.disabled = true
    // saveKeys throws when the host refuses the write, so «Сохранено» is never shown for nothing
    status.textContent = await saveStatus(() => saveKeys(bridge, { groqKey: groqInput.value.trim() }))
    saveBtn.disabled = !keysLoaded
  })

  async function load() {
    retryBtn.hidden = true
    try {
      const keys = await loadKeys(bridge) // strict: throws on failure
      groqInput.value = keys.groqKey
      keysLoaded = true
      status.textContent = ''
    } catch {
      keysLoaded = false
      status.textContent = 'Не удалось прочитать настройки'
      retryBtn.hidden = false
    }
    saveBtn.disabled = !keysLoaded
    groqInput.disabled = !keysLoaded
  }
  retryBtn.addEventListener('click', () => void load())

  function renderBridge() {
    const s = bridgeStatus()
    bridgeLine.textContent = bridgeStatusText(s)
    bridgeLine.className = s === 'connected' ? 'result ok' : 'result err'
  }

  // chat block: plain text only, re-rendered only when content changes
  let lastChat = ''
  function renderChat() {
    const items = formatChat(getState().history)
    const sig = JSON.stringify(items)
    if (sig === lastChat) return
    lastChat = sig
    chatBox.replaceChildren()
    if (items.length === 0) {
      chatBox.append(el('p', { class: 'muted' }, 'Пока пусто'))
      return
    }
    for (const it of items) {
      chatBox.append(el('div', { class: 'msg' }, el('b', {}, it.label + ': '), el('span', {}, it.text)))
    }
  }

  function tick() {
    renderBridge()
    renderChat()
  }

  root.replaceChildren(
    el('h1', {}, 'G2 Chat'),
    status,
    el('section', {}, bridgeLine),
    field('Ключ Groq (голос)', groqInput, 'https://console.groq.com/keys', groqCheck, groqResult),
    el('div', { class: 'row' }, saveBtn, retryBtn),
    el('section', {}, el('h2', {}, 'Текущий чат'), chatBox),
  )
  tick()
  setInterval(tick, 2000)
  void load()
}
