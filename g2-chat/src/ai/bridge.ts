import { toModelMath } from '../text/sanitize';
import { BRIDGE_ERROR_KINDS, ChatError, type BridgeErrorKind, type ChatErrorKind, type ChatMsg } from './errors';

export type { BridgeErrorKind } from './errors';
export type BridgeStatus = 'connected' | 'connecting' | 'down';

export const BRIDGE_URL = 'ws://127.0.0.1:8777';

/** ChatGPT has no system prompt here, so this goes in front of the first question of every chat. */
export const FORMAT_HINT =
  'Отвечай по-русски, кратко, обычным текстом без markdown и LaTeX. Для примеров — первой строкой ответ, затем 1–3 шага.';

/** Text to send for the last (user) message: the hint is prepended while the chat has no answer yet. */
export function promptFor(history: ChatMsg[]): string {
  const last = history[history.length - 1];
  const text = toModelMath(last?.role === 'user' ? last.content : '');
  return history.some((m) => m.role === 'assistant') ? text : `${FORMAT_HINT}\n\n${text}`;
}

const NO_BRIDGE_MS = 10_000;
const CONNECT_TIMEOUT_MS = 5_000;
const BACKOFF_MS = [1_000, 2_000, 4_000];
const BACKOFF_CAP_MS = 5_000;
/** Close code the bridge uses when another client took over the connection. */
const CLOSE_REPLACED = 4000;
/** Client-side safety limit after an ask is first delivered (the bridge itself gives up at 120 s). */
const ANSWER_LIMIT_MS = 150_000;
const OPEN = 1;

interface Pending {
  id: string;
  text: string;
  onStatus?: (s: string) => void;
  resolve: (text: string) => void;
  reject: (e: unknown) => void;
  /** Delivered to an open socket at least once (then a drop needs a `cancel` on abort). */
  delivered: boolean;
  /** The 10 s without a connection passed; fails with no_bridge on the next failed attempt. */
  expired: boolean;
  timer?: ReturnType<typeof setTimeout>;
  /** The ANSWER_LIMIT_MS safety timer, started on the first delivery. */
  limit?: ReturnType<typeof setTimeout>;
  cleanup: () => void;
}

function abortError(): Error {
  const e = new Error('Aborted');
  e.name = 'AbortError';
  return e;
}

/**
 * WebSocket client for the G2 Bridge app (ws://127.0.0.1:8777). Keeps one socket open, reconnects
 * with backoff 1 s, 2 s, 4 s, then every 5 s, and re-sends pending asks with the same id after a
 * reconnect (the bridge answers those from its cache instead of asking ChatGPT again).
 * An ask fails with `no_bridge` when there was no connection for 10 s; once a connection attempt
 * is in progress at that moment, its outcome decides (a resumed WebView fires overdue timers first).
 * An ask with no outcome 150 s after its first delivery fails with `timeout` (and is cancelled).
 * Closed with 4000 ("replaced" by another client): the next attempt waits 5 s, so two WebViews do
 * not keep taking the connection from each other.
 */
export class BridgeClient {
  private readonly url: string;
  private readonly WS: typeof WebSocket;
  private ws: WebSocket | null = null;
  private attempt = 0;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private connectTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly pending = new Map<string, Pending>();
  /** Control messages (new-chat, cancel) waiting for a connection, in order. */
  private outbox: { msg: Record<string, unknown>; sent?: () => void }[] = [];
  private closed = false;
  /** The current socket reached OPEN. */
  private live = false;

  constructor(opts: { url?: string; WebSocketImpl?: typeof WebSocket } = {}) {
    this.url = opts.url ?? BRIDGE_URL;
    this.WS = opts.WebSocketImpl ?? globalThis.WebSocket;
    this.connect();
  }

  status(): BridgeStatus {
    if (this.ws?.readyState === OPEN) return 'connected';
    return this.ws ? 'connecting' : 'down';
  }

  ask(id: string, text: string, onStatus?: (s: string) => void, signal?: AbortSignal): Promise<string> {
    return new Promise<string>((resolve, reject) => {
      if (this.closed || signal?.aborted) return reject(abortError());
      const replaced = this.pending.get(id);
      if (replaced) { this.drop(replaced); replaced.reject(abortError()); }
      const onAbort = () => {
        const p = this.pending.get(id);
        if (!p) return;
        this.drop(p);
        if (p.delivered) this.sendOrQueue({ t: 'cancel', id });
        reject(abortError());
      };
      const p: Pending = {
        id, text, onStatus, resolve, reject, delivered: false, expired: false,
        cleanup: () => signal?.removeEventListener('abort', onAbort),
      };
      signal?.addEventListener('abort', onAbort);
      this.pending.set(id, p);
      if (this.isOpen()) this.deliver(p);
      else {
        this.watch(p);
        this.connectNowIfIdle();
      }
    });
  }

  /** Fire-and-forget: resolves once `new-chat` is written to the socket (queued while the bridge is down). */
  newChat(): Promise<void> {
    return new Promise<void>((resolve) => {
      if (this.isOpen()) {
        this.write({ t: 'new-chat' });
        return resolve();
      }
      const queued = this.outbox.find((o) => o.msg.t === 'new-chat');
      if (queued) {
        const prev = queued.sent;
        queued.sent = () => { prev?.(); resolve(); };
      } else this.outbox.push({ msg: { t: 'new-chat' }, sent: resolve });
      this.connectNowIfIdle();
    });
  }

  /** Stop for good: no reconnects, pending asks are rejected with AbortError. */
  close(): void {
    this.closed = true;
    this.clearTimers();
    for (const p of [...this.pending.values()]) { this.drop(p); p.reject(abortError()); }
    const ws = this.ws;
    this.ws = null;
    this.live = false;
    if (ws) { this.detach(ws); try { ws.close(); } catch { /* ignore */ } }
  }

  // ---- connection -----------------------------------------------------------

  private isOpen(): boolean {
    return this.ws?.readyState === OPEN;
  }

  private connect(): void {
    if (this.closed || this.ws) return;
    if (this.retryTimer) { clearTimeout(this.retryTimer); this.retryTimer = null; }
    let ws: WebSocket;
    try {
      ws = new this.WS(this.url);
    } catch {
      this.onFailure();
      return;
    }
    this.ws = ws;
    ws.onopen = () => { if (this.ws === ws) this.onOpen(); };
    ws.onmessage = (e: MessageEvent) => { if (this.ws === ws) this.onMessage(e.data); };
    ws.onclose = (e: CloseEvent) => { if (this.ws === ws) this.onClosed(ws, e?.code); };
    ws.onerror = () => { /* onclose follows */ };
    this.connectTimer = setTimeout(() => {
      this.connectTimer = null;
      if (this.ws === ws && ws.readyState !== OPEN) {
        this.detach(ws);
        try { ws.close(); } catch { /* ignore */ }
        this.onClosed(ws);
      }
    }, CONNECT_TIMEOUT_MS);
  }

  private connectNowIfIdle(): void {
    if (!this.ws && !this.closed) this.connect();
  }

  private detach(ws: WebSocket): void {
    ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
  }

  private onOpen(): void {
    if (this.connectTimer) { clearTimeout(this.connectTimer); this.connectTimer = null; }
    this.attempt = 0;
    this.live = true;
    this.write({ t: 'ping' });
    const out = this.outbox;
    this.outbox = [];
    for (const o of out) { this.write(o.msg); o.sent?.(); }
    for (const p of this.pending.values()) this.deliver(p);
  }

  private onClosed(ws: WebSocket, code?: number): void {
    if (this.ws !== ws) return;
    const wasOpen = this.live;
    this.live = false;
    if (this.connectTimer) { clearTimeout(this.connectTimer); this.connectTimer = null; }
    this.ws = null;
    if (wasOpen) {
      // a live connection dropped: the bridge still has the asks, give it 10 s to come back
      for (const p of this.pending.values()) this.watch(p);
    }
    this.onFailure(code === CLOSE_REPLACED ? BACKOFF_CAP_MS : undefined);
  }

  /** A connection attempt failed (or a live one dropped): fail expired asks, schedule the next try. */
  private onFailure(minDelay = 0): void {
    for (const p of [...this.pending.values()]) {
      if (p.expired) { this.drop(p); p.reject(new ChatError('no_bridge')); }
    }
    if (this.closed) return;
    const delay = Math.max(minDelay, Math.min(BACKOFF_MS[this.attempt] ?? BACKOFF_CAP_MS, BACKOFF_CAP_MS));
    this.attempt++;
    this.retryTimer = setTimeout(() => { this.retryTimer = null; this.connect(); }, delay);
  }

  // ---- requests -------------------------------------------------------------

  private watch(p: Pending): void {
    if (p.timer) clearTimeout(p.timer);
    p.expired = false;
    p.timer = setTimeout(() => {
      p.timer = undefined;
      if (this.isOpen() || this.pending.get(p.id) !== p) return;
      p.expired = true;
      this.connectNowIfIdle(); // the result of this (or the running) attempt decides
    }, NO_BRIDGE_MS);
  }

  private deliver(p: Pending): void {
    if (p.timer) { clearTimeout(p.timer); p.timer = undefined; }
    p.expired = false;
    p.delivered = true;
    if (!p.limit) {
      p.limit = setTimeout(() => {
        p.limit = undefined;
        if (this.pending.get(p.id) !== p) return;
        this.drop(p);
        this.sendOrQueue({ t: 'cancel', id: p.id });
        p.reject(new ChatError('timeout'));
      }, ANSWER_LIMIT_MS);
    }
    this.write({ t: 'ask', id: p.id, text: p.text });
  }

  private drop(p: Pending): void {
    if (p.timer) clearTimeout(p.timer);
    if (p.limit) { clearTimeout(p.limit); p.limit = undefined; }
    p.cleanup();
    if (this.pending.get(p.id) === p) this.pending.delete(p.id);
  }

  private sendOrQueue(msg: Record<string, unknown>): void {
    if (this.isOpen()) this.write(msg);
    else this.outbox.push({ msg });
  }

  private write(msg: Record<string, unknown>): void {
    try {
      this.ws?.send(JSON.stringify(msg));
    } catch { /* socket is going away; onclose will follow */ }
  }

  private onMessage(data: unknown): void {
    let m: { t?: unknown; id?: unknown; state?: unknown; text?: unknown; kind?: unknown };
    try {
      m = JSON.parse(String(data));
    } catch {
      return;
    }
    if (!m || typeof m !== 'object' || typeof m.id !== 'string') return; // pong, new-chat errors (id null)
    const p = this.pending.get(m.id);
    if (!p) return;
    if (m.t === 'status' && typeof m.state === 'string') p.onStatus?.(m.state);
    else if (m.t === 'reply' && typeof m.text === 'string') { this.drop(p); p.resolve(m.text); }
    else if (m.t === 'error') {
      const kind: ChatErrorKind = BRIDGE_ERROR_KINDS.includes(m.kind as BridgeErrorKind) ? (m.kind as BridgeErrorKind) : 'network';
      this.drop(p);
      p.reject(new ChatError(kind));
    }
  }

  private clearTimers(): void {
    if (this.retryTimer) { clearTimeout(this.retryTimer); this.retryTimer = null; }
    if (this.connectTimer) { clearTimeout(this.connectTimer); this.connectTimer = null; }
  }
}
