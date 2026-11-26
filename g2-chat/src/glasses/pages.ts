import {
  ListContainerProperty,
  ListItemContainerProperty,
  TextContainerProperty,
} from '@evenrealities/even_hub_sdk'
import { getTextWidth } from '@evenrealities/pretext'
import { MENU_ITEMS, type AppError, type AppState } from '../app/state'
import { renderWheel } from '../input/wheel'
import { errorText } from '../ai/errors'
import { LINE_HEIGHT, MAX_PAGE_CHARS, paginate } from '../text/paginate'

export type PageSpec = { kind: 'list' | 'text'; containers: unknown[] }

const W = 576
const H = 288
const PAD = 4

// Header: y 0–32
const HEADER = { id: 1, name: 'header', y: 0, h: 32, pad: 2 }
// input layout: text line y 40–200, wheel y 220–288 (captures events)
const INPUT = { id: 2, name: 'input', y: 40, h: 160 }
const WHEEL = { id: 3, name: 'wheel', y: 220, h: 68 }
// status/answer layout: one body box y 40–288 (captures events)
const BODY = { id: 2, name: 'body', y: 40, h: H - 40 }
// list layouts
const LIST = { id: 2, y: 36, h: H - 36 }

/** Inner box (container minus padding) of the answer body — pass to paginate(). */
export const ANSWER_BOX = { width: W - 2 * PAD, height: BODY.h - 2 * PAD }
const INPUT_BOX = { width: W - 2 * PAD, height: INPUT.h - 2 * PAD }

const nonEmpty = (s: string) => (s === '' ? ' ' : s.slice(0, MAX_PAGE_CHARS))

/** The only assistant: questions go to the ChatGPT app via G2 Bridge. */
export const ASSISTANT_LABEL = 'ChatGPT'

export function errorMessage(e: AppError): string {
  if (e.kind === 'silence') return 'Не расслышал'
  if (e.source === 'voice' && e.kind === 'no_key') return 'Нет ключа голоса — открой настройки'
  if (e.source === 'voice' && e.kind === 'timeout') return 'Долго нет ответа, тап — повторить'
  return errorText(e.kind)
}

/** "G2 Chat" on the left, `right` pushed towards the right edge with spaces (no alignment in firmware). */
function headerLine(right: string): string {
  const left = 'G2 Chat'
  if (!right) return left
  const inner = W - 2 * HEADER.pad
  const space = Math.max(1, getTextWidth(' '))
  const free = inner - getTextWidth(left) - getTextWidth(right) - space // one space of slack against wrapping
  const n = Math.max(2, Math.floor(free / space))
  return left + ' '.repeat(n) + right
}

function headerRight(s: AppState): string {
  const label = ASSISTANT_LABEL
  if (s.screen === 'answer' && !s.error && s.pages.length > 1) return `${label}  ${s.page + 1}/${s.pages.length}`
  return label
}

function text(c: { id: number; name: string; y: number; h: number; pad?: number }, content: string, capture = false) {
  return new TextContainerProperty({
    xPosition: 0,
    yPosition: c.y,
    width: W,
    height: c.h,
    borderWidth: 0,
    borderColor: 0,
    paddingLength: c.pad ?? PAD,
    containerID: c.id,
    containerName: c.name,
    content: nonEmpty(content),
    isEventCapture: capture ? 1 : 0,
  })
}

function list(name: string, items: string[]) {
  return new ListContainerProperty({
    xPosition: 0,
    yPosition: LIST.y,
    width: W,
    height: LIST.h,
    borderWidth: 0,
    borderColor: 0,
    paddingLength: PAD,
    containerID: LIST.id,
    containerName: name,
    isEventCapture: 1,
    itemContainer: new ListItemContainerProperty({
      itemCount: items.length,
      itemWidth: 0,
      isItemSelectBorderEn: 1,
      itemName: items.map((i) => i.slice(0, 64)),
    }),
  })
}

function inputText(s: AppState): string {
  const err = s.error ? errorMessage(s.error) : ''
  const box = err ? { ...INPUT_BOX, height: INPUT_BOX.height - 2 * LINE_HEIGHT } : INPUT_BOX
  const typed = s.input.text === '' ? '' : paginate(s.input.text, { ...box, width: box.width - 12 }).at(-1) ?? ''
  const line = typed + '|'
  return err ? `${line}\n\n${err}` : line
}

function bodyText(s: AppState): string {
  switch (s.screen) {
    case 'recording': return '● Говори… тап — стоп'
    case 'transcribing': return 'Распознаю…'
    case 'waiting': return `Думаю… (${ASSISTANT_LABEL})`
    default:
      if (s.error) return errorMessage(s.error)
      return s.pages[s.page] ?? ''
  }
}

/** Layout key: equal keys mean the same containers, so text can be updated in place. */
function layout(s: AppState): string {
  switch (s.screen) {
    case 'menu':
    case 'input':
      return s.screen
    default:
      return 'body'
  }
}

export function buildPage(s: AppState): PageSpec {
  const header = text(HEADER, headerLine(headerRight(s)))
  switch (s.screen) {
    case 'menu':
      return { kind: 'list', containers: [header, list('menu', MENU_ITEMS)] }
    case 'input':
      return {
        kind: 'text',
        containers: [header, text(INPUT, inputText(s)), text(WHEEL, renderWheel(s.input), true)],
      }
    default:
      return { kind: 'text', containers: [header, text(BODY, bodyText(s), true)] }
  }
}

/** Split a page into the arrays rebuildPageContainer / createStartUpPageContainer expect. */
export function toRebuild(spec: PageSpec): {
  containerTotalNum: number
  textObject?: TextContainerProperty[]
  listObject?: ListContainerProperty[]
} {
  const textObject = spec.containers.filter((c): c is TextContainerProperty => c instanceof TextContainerProperty)
  const listObject = spec.containers.filter((c): c is ListContainerProperty => c instanceof ListContainerProperty)
  return {
    containerTotalNum: spec.containers.length,
    ...(textObject.length ? { textObject } : {}),
    ...(listObject.length ? { listObject } : {}),
  }
}

/** In-place text updates from prev to next; null when the layout changed and a rebuild is needed. */
export function textUpdates(
  prev: AppState,
  next: AppState,
): { id: number; name: string; content: string }[] | null {
  if (layout(prev) !== layout(next)) return null
  const a = buildPage(prev).containers
  const b = buildPage(next).containers
  const lists = (cs: unknown[]) =>
    JSON.stringify(cs.filter((c) => c instanceof ListContainerProperty).map((c) => (c as ListContainerProperty).itemContainer?.itemName))
  if (lists(a) !== lists(b)) return null
  const out: { id: number; name: string; content: string }[] = []
  for (const c of b) {
    if (!(c instanceof TextContainerProperty)) continue
    const old = a.find((p) => p instanceof TextContainerProperty && p.containerID === c.containerID) as TextContainerProperty | undefined
    if (old?.content !== c.content) out.push({ id: c.containerID!, name: c.containerName!, content: c.content ?? ' ' })
  }
  return out
}

/** After startup/restore: an answer screen with no pages but a stored reply gets re-paginated. */
export function ensurePages(s: AppState): AppState {
  if (s.screen !== 'answer' || s.pages.length > 0 || s.error) return s
  const last = s.history[s.history.length - 1]
  if (last?.role !== 'assistant') return s
  return { ...s, pages: paginate(last.content, ANSWER_BOX), page: 0 }
}
