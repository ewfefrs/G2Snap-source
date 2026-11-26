import { describe, it, expect } from 'vitest'
import { buildPage, textUpdates, errorMessage, ensurePages, toRebuild } from './pages'
import { initialState, type AppState, type Screen } from '../app/state'

const base = (o: Partial<AppState> = {}): AppState => ({ ...initialState(), ...o })
const SCREENS: Screen[] = ['menu', 'input', 'recording', 'transcribing', 'waiting', 'answer']

type C = { containerName?: string; isEventCapture?: number; content?: string; containerID?: number; itemContainer?: { itemName?: string[] } }
const cs = (s: AppState) => buildPage(s).containers as C[]
const BLANK = /[⌫⏎🎤␣✓]/u

describe('buildPage', () => {
  for (const screen of SCREENS) {
    it(`${screen}: one capture container, valid names, content <= 1000`, () => {
      const s = base({
        screen,
        pages: screen === 'answer' ? ['x'.repeat(1000)] : [],
        input: { text: 'я'.repeat(3000), mode: 'num', pos: 0 },
      })
      const list = cs(s)
      expect(list.filter((c) => c.isEventCapture === 1)).toHaveLength(1)
      const names = list.map((c) => c.containerName ?? '')
      expect(new Set(names).size).toBe(names.length)
      const ids = list.map((c) => c.containerID)
      expect(new Set(ids).size).toBe(ids.length)
      for (const n of names) {
        expect(n.length).toBeGreaterThan(0)
        expect(n.length).toBeLessThanOrEqual(16)
      }
      for (const c of list) {
        if (c.content !== undefined) {
          expect(c.content.length).toBeGreaterThan(0)
          expect(c.content.length).toBeLessThanOrEqual(1000)
          expect(c.content).not.toMatch(BLANK)
        }
      }
    })
  }

  it('menu is a list, others text', () => {
    expect(buildPage(base({ screen: 'menu' })).kind).toBe('list')
    expect(buildPage(base({ screen: 'input' })).kind).toBe('text')
    expect(buildPage(base({ screen: 'answer' })).kind).toBe('text')
  })

  it('menu: «Новый чат», «Продолжить» only', () => {
    const items = cs(base({ screen: 'menu' })).find((c) => c.itemContainer)!.itemContainer!.itemName!
    expect(items).toEqual(['Новый чат', 'Продолжить'])
  })

  it('header shows «ChatGPT» on every screen', () => {
    for (const screen of SCREENS) {
      const header = cs(base({ screen })).find((c) => c.containerName === 'header')!
      expect(header.content).toMatch(/^G2 Chat +ChatGPT/)
    }
  })

  it('status texts', () => {
    const body = (s: AppState) => cs(s).map((c) => c.content ?? '').join('\n')
    expect(body(base({ screen: 'recording' }))).toContain('● Говори… тап — стоп')
    expect(body(base({ screen: 'transcribing' }))).toContain('Распознаю…')
    expect(body(base({ screen: 'waiting' }))).toContain('Думаю… (ChatGPT)')
  })

  it('answer shows the current page and page number', () => {
    const s = base({ screen: 'answer', pages: ['one', 'two'], page: 1 })
    const all = cs(s).map((c) => c.content ?? '').join('\n')
    expect(all).toContain('two')
    expect(all).toContain('2/2')
  })

  it('answer with error shows the error text', () => {
    const s = base({ screen: 'answer', error: { kind: 'ui_changed' } })
    expect(cs(s).map((c) => c.content).join('\n')).toContain('Интерфейс ChatGPT изменился')
  })

  it('input shows the typed text and the wheel', () => {
    const all = cs(base({ screen: 'input', input: { text: '2+2', mode: 'num', pos: 0 } })).map((c) => c.content ?? '').join('\n')
    expect(all).toContain('2+2')
    expect(all).toContain('[OK]')
  })

  it('toRebuild splits containers by kind', () => {
    const r = toRebuild(buildPage(base({ screen: 'input' })))
    expect(r.containerTotalNum).toBe(3)
    expect(r.textObject).toHaveLength(3)
    expect(r.listObject).toBeUndefined()
    const m = toRebuild(buildPage(base({ screen: 'menu' })))
    expect(m.listObject).toHaveLength(1)
    expect(m.textObject).toHaveLength(1)
    expect(m.containerTotalNum).toBe(2)
  })
})

describe('errorMessage', () => {
  it('maps kinds to copy', () => {
    expect(errorMessage({ kind: 'silence' })).toBe('Не расслышал')
    expect(errorMessage({ kind: 'no_key', source: 'voice' })).toBe('Нет ключа голоса — открой настройки')
    expect(errorMessage({ kind: 'no_key' })).toBe('Нет ключа — открой настройки на телефоне')
    expect(errorMessage({ kind: 'network', source: 'voice' })).toBe('Нет сети, тап — повторить')
    expect(errorMessage({ kind: 'timeout', source: 'voice' })).toBe('Долго нет ответа, тап — повторить')
    expect(errorMessage({ kind: 'bad_key', source: 'voice' })).toBe('Неверный ключ Groq')
  })
  it('bridge error copy', () => {
    expect(errorMessage({ kind: 'no_bridge', retry: 'chat' })).toBe('Открой G2 Bridge на телефоне')
    expect(errorMessage({ kind: 'no_service' })).toBe('Включи G2 Bridge в Спец. возможностях')
    expect(errorMessage({ kind: 'no_app' })).toBe('ChatGPT не найден на телефоне')
    expect(errorMessage({ kind: 'ui_changed' })).toBe('Интерфейс ChatGPT изменился')
    expect(errorMessage({ kind: 'timeout', retry: 'chat' })).toBe('ChatGPT долго отвечает, тап — повторить')
    expect(errorMessage({ kind: 'locked', retry: 'chat' })).toBe('Разблокируй телефон, тап — повторить')
    expect(errorMessage({ kind: 'busy' })).toBe('Подожди, ChatGPT ещё отвечает')
  })
  it('input screen shows voice error', () => {
    const s = base({ screen: 'input', error: { kind: 'silence' } })
    expect(cs(s).map((c) => c.content).join('\n')).toContain('Не расслышал')
  })
})

describe('textUpdates', () => {
  it('input -> input differing only in pos: one wheel update', () => {
    const a = base({ screen: 'input', input: { text: '2', mode: 'num', pos: 3 } })
    const b = { ...a, input: { ...a.input, pos: 4 } }
    const u = textUpdates(a, b)
    expect(u).not.toBeNull()
    expect(u).toHaveLength(1)
    const wheel = cs(b).find((c) => c.isEventCapture === 1)!
    expect(u![0].id).toBe(wheel.containerID)
    expect(u![0].name).toBe(wheel.containerName)
    expect(u![0].content).toBe(wheel.content)
  })
  it('input -> answer needs rebuild', () => {
    expect(textUpdates(base({ screen: 'input' }), base({ screen: 'answer', pages: ['a'] }))).toBeNull()
  })
  it('menu -> input needs rebuild', () => {
    expect(textUpdates(base({ screen: 'menu' }), base({ screen: 'input' }))).toBeNull()
  })
  it('waiting -> answer updates in place', () => {
    const u = textUpdates(base({ screen: 'waiting' }), base({ screen: 'answer', pages: ['42'] }))
    expect(u).not.toBeNull()
    expect(u!.map((x) => x.content).join('\n')).toContain('42')
  })
  it('identical states: no updates', () => {
    const s = base({ screen: 'menu' })
    expect(textUpdates(s, s)).toEqual([])
  })
})

describe('ensurePages', () => {
  it('re-paginates the last assistant message on answer with empty pages', () => {
    const s = base({ screen: 'answer', pages: [], page: 3, history: [{ role: 'user', content: 'q' }, { role: 'assistant', content: 'четыре' }] })
    const r = ensurePages(s)
    expect(r.pages).toEqual(['четыре'])
    expect(r.page).toBe(0)
  })
  it('leaves error answer screens alone', () => {
    const s = base({ screen: 'answer', pages: [], error: { kind: 'network', retry: 'chat' }, history: [{ role: 'user', content: 'q' }, { role: 'assistant', content: 'a' }] })
    expect(ensurePages(s)).toBe(s)
  })
  it('no-op when pages exist or last is user', () => {
    const s1 = base({ screen: 'answer', pages: ['x'] })
    expect(ensurePages(s1)).toBe(s1)
    const s2 = base({ screen: 'answer', pages: [], history: [{ role: 'user', content: 'q' }] })
    expect(ensurePages(s2)).toBe(s2)
  })
})
