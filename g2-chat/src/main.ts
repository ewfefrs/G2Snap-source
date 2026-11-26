import {
  waitForEvenAppBridge,
  CreateStartUpPageContainer,
  RebuildPageContainer,
  TextContainerUpgrade,
  type EvenHubEvent,
} from '@evenrealities/even_hub_sdk'
import { initialState, reduce } from './app/reducer'
import type { AppEvent, AppState, Effect } from './app/state'
import { buildPage, textUpdates, toRebuild, ensurePages, ANSWER_BOX } from './glasses/pages'
import { toGesture, lifecycle } from './glasses/events'
import { loadSettings, loadChat, saveChat, refreshKeys, type Keys } from './storage'
import { toSnapshot, fromSnapshot } from './app/snapshot'
import { setBackgroundState, onBackgroundRestore } from './background'
import { ChatError, type ChatErrorKind } from './ai/errors'
import { BridgeClient, promptFor } from './ai/bridge'
import { stripMarkdown } from './text/sanitize'
import { paginate } from './text/paginate'
import { PcmRecorder } from './voice/recorder'
import { transcribe } from './voice/groq'
import { mountSettings } from './phone/settings'

const BRIDGE_TIMEOUT_MS = 8_000
const VOICE_TIMEOUT_MS = 30_000

let state: AppState = initialState()
let ready = false
let pendingRestore: Record<string, unknown> | null = null

// Bridge request ids: `${session}-${reqId}`. A reconnect re-sends the same id (the bridge answers
// from its cache); a retry gets a new reqId, so a new id. The session is renewed on every restore
// (reqId may go back then), and the in-flight id travels in the snapshot to be resumed as is.
const newSession = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6)
let session = newSession()
let askId: string | null = null
let resumeAsk: { reqId: number; id: string } | null = null

// Background state persistence — survives host background/foreground migration.
// Keys are never part of the snapshot; they are re-read from storage.
setBackgroundState('app', () => ({ ...toSnapshot(state), ...(state.screen === 'waiting' && askId ? { bridgeAsk: askId } : {}) }))
onBackgroundRestore('app', (saved) => {
  if (ready) applyRestore(saved)
  else pendingRestore = saved
})

const bridge = await waitForEvenAppBridge()

// G2 Bridge (Android app driving ChatGPT) on ws://127.0.0.1:8777; the socket stays open between asks
const chatgpt = new BridgeClient()

let keys: Keys = await loadSettings(bridge)
state = { ...state, history: await loadChat(bridge) }

const recorder = new PcmRecorder()
let recording = false
let chatCtrl: AbortController | null = null
let voiceCtrl: AbortController | null = null
let rendered: AppState | null = null

// ---- serialized bridge calls -------------------------------------------------
let chain: Promise<unknown> = Promise.resolve()
function withTimeout<T>(p: Promise<T>, ms = BRIDGE_TIMEOUT_MS): Promise<T> {
  return Promise.race([p, new Promise<T>((_, rej) => setTimeout(() => rej(new Error('bridge timeout')), ms))])
}
function enqueue(f: () => Promise<unknown>): Promise<void> {
  const next = chain.then(() => withTimeout(f())).then(
    () => undefined,
    (e) => console.error('[g2chat] bridge call failed:', (e as Error)?.message ?? e),
  )
  chain = next
  return next
}

let renderScheduled = false
function render(force = false) {
  if (force) rendered = null
  if (renderScheduled) return
  renderScheduled = true
  enqueue(async () => {
    renderScheduled = false
    const next = state
    const ups = rendered ? textUpdates(rendered, next) : null
    if (ups === null) {
      await bridge.rebuildPageContainer(new RebuildPageContainer(toRebuild(buildPage(next))))
    } else {
      for (const u of ups) {
        await bridge.textContainerUpgrade(
          new TextContainerUpgrade({ containerID: u.id, containerName: u.name, contentOffset: 0, contentLength: 0, content: u.content }),
        )
      }
    }
    rendered = next
  })
}

// ---- state machine -----------------------------------------------------------
function dispatch(e: AppEvent) {
  const r = reduce(state, e)
  // e.g. menu → «Продолжить» after a cold start: history is loaded but pages are not
  state = ensurePages(r.state)
  render()
  for (const fx of r.effects) run(fx)
}

function applyRestore(saved: Record<string, unknown>) {
  state = fromSnapshot(state, saved) // unknown screen → 'menu'
  session = newSession()
  // a restored 'waiting' re-sends the same bridge id (see the 'restored' reducer case)
  resumeAsk = state.screen === 'waiting' && typeof saved?.bridgeAsk === 'string' ? { reqId: state.reqId, id: saved.bridgeAsk } : null
  dispatch({ type: 'restored' })
  render(true)
}

const isAbort = (e: unknown) => (e as Error)?.name === 'AbortError'
const kindOf = (e: unknown): ChatErrorKind => (e instanceof ChatError ? e.kind : 'network')

/** Keys may be edited on the phone at any time — re-read them; on a failed read keep the previous ones. */
async function freshKeys(): Promise<Keys> {
  keys = await refreshKeys({ getLocalStorage: (k) => withTimeout(bridge.getLocalStorage(k)), setLocalStorage: (k, v) => bridge.setLocalStorage(k, v) }, keys)
  return keys
}

async function sendChat(reqId: number) {
  const id = resumeAsk?.reqId === reqId ? resumeAsk.id : `${session}-${reqId}`
  resumeAsk = null
  if (chatCtrl && askId === id) return // already in flight (restore inside the same WebView)
  chatCtrl?.abort()
  const ctrl = new AbortController()
  chatCtrl = ctrl
  askId = id
  // only the new question goes out (the ChatGPT app keeps the conversation); FORMAT_HINT on a chat's first one
  const question = promptFor(state.history)
  try {
    const raw = await chatgpt.ask(id, question, undefined, ctrl.signal)
    if (ctrl.signal.aborted) return
    const text = stripMarkdown(raw)
    dispatch({ type: 'reply', reqId, text, pages: paginate(text, ANSWER_BOX) })
  } catch (e) {
    if (isAbort(e) || ctrl.signal.aborted) return // cancelled; reducer already left 'waiting'
    dispatch({ type: 'fail', reqId, kind: kindOf(e) })
  } finally {
    if (chatCtrl === ctrl) {
      chatCtrl = null
      askId = null
    }
  }
}

async function stopAndTranscribe() {
  // run() is called synchronously from dispatch, so this is the id of the recording being stopped
  const voiceId = state.voiceId
  recording = false
  enqueue(() => bridge.audioControl(false))
  if (recorder.isSilent()) {
    recorder.reset()
    dispatch({ type: 'heard', voiceId, text: '' })
    return
  }
  const wav = recorder.toWav()
  recorder.reset()
  // created before the key read, so a cancel (micCancel) during it aborts the whole attempt
  voiceCtrl?.abort()
  const ctrl = new AbortController()
  voiceCtrl = ctrl
  let timedOut = false
  const timer = setTimeout(() => { timedOut = true; ctrl.abort() }, VOICE_TIMEOUT_MS)
  try {
    const { groqKey } = await freshKeys()
    if (ctrl.signal.aborted) throw new DOMException('Aborted', 'AbortError')
    if (!groqKey) {
      dispatch({ type: 'voiceFail', voiceId, kind: 'no_key' })
      return
    }
    const text = await transcribe({ key: groqKey, wav, signal: ctrl.signal })
    dispatch({ type: 'heard', voiceId, text })
  } catch (e) {
    if (timedOut) dispatch({ type: 'voiceFail', voiceId, kind: 'timeout' })
    else if (!isAbort(e) && !ctrl.signal.aborted) dispatch({ type: 'voiceFail', voiceId, kind: kindOf(e) })
  } finally {
    clearTimeout(timer)
    if (voiceCtrl === ctrl) voiceCtrl = null
  }
}

function run(fx: Effect) {
  switch (fx.type) {
    case 'send':
      void sendChat(fx.reqId)
      return
    case 'micStart':
      recorder.reset()
      recording = true
      enqueue(() => bridge.audioControl(true))
      return
    case 'micStop':
      void stopAndTranscribe()
      return
    case 'micCancel':
      recording = false
      voiceCtrl?.abort()
      recorder.reset()
      enqueue(() => bridge.audioControl(false))
      return
    case 'abort':
      chatCtrl?.abort()
      return
    case 'exit':
      enqueue(() => bridge.shutDownPageContainer(1))
      return
    case 'save': {
      const history = state.history
      // never rewrites the key record — only the chat (a refused write is logged by enqueue)
      enqueue(() => saveChat(bridge, history))
      return
    }
    case 'newChat':
      // fire-and-forget: queued while the bridge is down; local history is already cleared
      void chatgpt.newChat()
      return
  }
}

// ---- startup -------------------------------------------------------------------
state = ensurePages(state)
const created = await bridge.createStartUpPageContainer(new CreateStartUpPageContainer(toRebuild(buildPage(state))))
if (created !== 0) console.error('[g2chat] startup page failed:', created)
rendered = state
ready = true

const appRoot = document.getElementById('app')
if (appRoot) {
  mountSettings(appRoot, bridge, () => ({ history: state.history }), () => chatgpt.status())
}

function onEvent(e: EvenHubEvent) {
  if (e.audioEvent) {
    if (!recording) return
    const pcm = e.audioEvent.audioPcm
    recorder.push(pcm instanceof Uint8Array ? pcm : new Uint8Array(pcm as ArrayLike<number>))
    if (recorder.isFull) {
      recording = false
      dispatch({ type: 'recFull' })
    }
    return
  }
  const life = lifecycle(e)
  if (life === 'exit') {
    teardown()
    return
  }
  if (life === 'foreground') {
    render(true)
    return
  }
  if (life) return
  const g = toGesture(e)
  if (g) dispatch(g)
}

const unsubscribe = bridge.onEvenHubEvent(onEvent)

function teardown() {
  recording = false
  chatCtrl?.abort() // sends `cancel` while the socket is open
  chatgpt.close()
  voiceCtrl?.abort()
  unsubscribe()
  void bridge.audioControl(false).catch(() => {})
}

if (pendingRestore) {
  const s = pendingRestore
  pendingRestore = null
  applyRestore(s)
}
