import { describe, it, expect } from 'vitest'
import { formatChat, checkMessage, silentWav, saveStatus, bridgeStatusText } from './helpers'

describe('formatChat', () => {
  it('labels roles in Russian', () => {
    expect(formatChat([{ role: 'user', content: '2+2' }, { role: 'assistant', content: '4' }])).toEqual([
      { label: 'Вы', text: '2+2' },
      { label: 'ИИ', text: '4' },
    ])
  })
  it('is empty for no history', () => {
    expect(formatChat([])).toEqual([])
  })
})

describe('checkMessage (Groq key)', () => {
  it('ok', () => {
    expect(checkMessage(null)).toBe('✓ Работает')
  })
  it('bad key', () => {
    expect(checkMessage('bad_key')).toBe('Неверный ключ Groq')
  })
  it('uses errorText for other kinds', () => {
    expect(checkMessage('rate_limit')).toBe('Лимит запросов Groq, подожди')
    expect(checkMessage('no_key')).toBe('Нет ключа — открой настройки на телефоне')
    expect(checkMessage('network')).toBe('Нет сети, тап — повторить')
  })
})

describe('bridgeStatusText', () => {
  it('connected / anything else', () => {
    expect(bridgeStatusText('connected')).toBe('Мост G2 Bridge: подключён')
    expect(bridgeStatusText('connecting')).toBe('Мост G2 Bridge: нет связи')
    expect(bridgeStatusText('down')).toBe('Мост G2 Bridge: нет связи')
  })
})

describe('silentWav', () => {
  it('is a 1 s 16 kHz mono wav', async () => {
    const b = silentWav()
    expect(b.size).toBe(44 + 32000)
    expect(b.type).toBe('audio/wav')
  })
})

describe('saveStatus', () => {
  it('«Сохранено» only when the save resolves', async () => {
    expect(await saveStatus(async () => {})).toBe('Сохранено')
  })
  it('an error message when the save throws (e.g. storage refused the write)', async () => {
    expect(await saveStatus(async () => { throw new Error('storage write refused') })).toBe('Не удалось сохранить')
  })
})
