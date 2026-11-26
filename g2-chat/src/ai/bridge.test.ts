import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { BridgeClient, FORMAT_HINT, promptFor } from './bridge';
import { ChatError } from './errors';

type Msg = Record<string, unknown>;

class FakeWS {
  static instances: FakeWS[] = [];
  static refuse = false;
  readyState = 0;
  sent: Msg[] = [];
  onopen: ((e: unknown) => void) | null = null;
  onmessage: ((e: { data: unknown }) => void) | null = null;
  onclose: ((e: unknown) => void) | null = null;
  onerror: ((e: unknown) => void) | null = null;
  constructor(public url: string) {
    FakeWS.instances.push(this);
    if (FakeWS.refuse) setTimeout(() => this.fail(), 0);
  }
  send(s: string) {
    if (this.readyState !== 1) throw new Error('not open');
    this.sent.push(JSON.parse(s));
  }
  close() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.onclose?.({});
  }
  // test helpers
  open() {
    this.readyState = 1;
    this.onopen?.({});
  }
  fail(code = 1006) {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.onerror?.({});
    this.onclose?.({ code });
  }
  recv(o: unknown) {
    this.onmessage?.({ data: typeof o === 'string' ? o : JSON.stringify(o) });
  }
}

const last = () => FakeWS.instances[FakeWS.instances.length - 1];
const make = () => new BridgeClient({ WebSocketImpl: FakeWS as unknown as typeof WebSocket });
const settle = <T>(p: Promise<T>) => {
  const out: { v?: T; e?: unknown; done: boolean } = { done: false };
  p.then((v) => { out.v = v; out.done = true; }, (e) => { out.e = e; out.done = true; });
  return out;
};
const flush = () => vi.advanceTimersByTimeAsync(0);

beforeEach(() => {
  vi.useFakeTimers();
  FakeWS.instances = [];
  FakeWS.refuse = false;
});
afterEach(() => {
  vi.useRealTimers();
});

describe('BridgeClient', () => {
  it('connects to ws://127.0.0.1:8777 and pings on open', () => {
    const c = make();
    expect(last().url).toBe('ws://127.0.0.1:8777');
    expect(c.status()).toBe('connecting');
    last().open();
    expect(c.status()).toBe('connected');
    expect(last().sent).toEqual([{ t: 'ping' }]);
  });

  it('ask → status → reply', async () => {
    const c = make();
    const ws = last();
    ws.open();
    const statuses: string[] = [];
    const r = settle(c.ask('s-1', '2+2', (s) => statuses.push(s)));
    expect(ws.sent).toContainEqual({ t: 'ask', id: 's-1', text: '2+2' });
    ws.recv({ t: 'status', id: 's-1', state: 'opening' });
    ws.recv({ t: 'status', id: 'other', state: 'thinking' });
    ws.recv({ t: 'reply', id: 'other', text: 'nope' });
    ws.recv('{garbage');
    ws.recv({ t: 'reply', id: 's-1', text: '4' });
    await flush();
    expect(statuses).toEqual(['opening']);
    expect(r.v).toBe('4');
  });

  it('an ask made before the socket opens is sent on open', async () => {
    const c = make();
    const r = settle(c.ask('s-1', 'q'));
    last().open();
    expect(last().sent).toEqual([{ t: 'ping' }, { t: 'ask', id: 's-1', text: 'q' }]);
    last().recv({ t: 'reply', id: 's-1', text: 'a' });
    await flush();
    expect(r.v).toBe('a');
  });

  it('socket drop while waiting → reconnect after 1 s, 2 s, 4 s → same ask re-sent → reply', async () => {
    const c = make();
    last().open();
    const r = settle(c.ask('s-7', 'вопрос'));
    last().fail();
    expect(c.status()).toBe('down');
    const n = FakeWS.instances.length;
    await vi.advanceTimersByTimeAsync(999);
    expect(FakeWS.instances.length).toBe(n);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeWS.instances.length).toBe(n + 1);
    last().fail();
    await vi.advanceTimersByTimeAsync(1999);
    expect(FakeWS.instances.length).toBe(n + 1);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeWS.instances.length).toBe(n + 2);
    last().fail();
    await vi.advanceTimersByTimeAsync(4000);
    expect(FakeWS.instances.length).toBe(n + 3);
    last().open();
    expect(last().sent).toEqual([{ t: 'ping' }, { t: 'ask', id: 's-7', text: 'вопрос' }]);
    last().recv({ t: 'reply', id: 's-7', text: 'ответ' });
    await flush();
    expect(r.v).toBe('ответ');
  });

  it('backoff is capped at 5 s and resets after a successful open', async () => {
    make();
    const delays: number[] = [];
    for (let i = 0; i < 5; i++) {
      const n = FakeWS.instances.length;
      last().fail();
      let t = 0;
      while (FakeWS.instances.length === n) { await vi.advanceTimersByTimeAsync(500); t += 500; }
      delays.push(t);
    }
    expect(delays).toEqual([1000, 2000, 4000, 5000, 5000]);
    last().open();
    const n = FakeWS.instances.length;
    last().fail();
    await vi.advanceTimersByTimeAsync(1000);
    expect(FakeWS.instances.length).toBe(n + 1);
  });

  it('no bridge for 10 s after an ask → ChatError no_bridge', async () => {
    FakeWS.refuse = true;
    const c = make();
    const r = settle(c.ask('s-1', 'q'));
    await vi.advanceTimersByTimeAsync(9_900);
    expect(r.done).toBe(false);
    await vi.advanceTimersByTimeAsync(200);
    expect(r.e).toBeInstanceOf(ChatError);
    expect((r.e as ChatError).kind).toBe('no_bridge');
  });

  it('the 10 s check defers to a connection attempt in progress (e.g. after a resume)', async () => {
    const c = make();
    last().open();
    const r = settle(c.ask('s-1', 'q'));
    last().fail();
    await vi.advanceTimersByTimeAsync(1000); // attempt #2 starts and hangs in CONNECTING
    await vi.advanceTimersByTimeAsync(9_500); // the 10 s mark passes while it is still connecting
    expect(r.done).toBe(false);
    last().open();
    expect(last().sent).toContainEqual({ t: 'ask', id: 's-1', text: 'q' });
    last().recv({ t: 'reply', id: 's-1', text: 'a' });
    await flush();
    expect(r.v).toBe('a');
  });

  it('error kind from the bridge → reject ChatError(kind); new-chat errors (id null) are ignored', async () => {
    const c = make();
    last().open();
    const r = settle(c.ask('s-1', 'q'));
    last().recv({ t: 'error', id: null, kind: 'busy' });
    await flush();
    expect(r.done).toBe(false);
    last().recv({ t: 'error', id: 's-1', kind: 'locked' });
    await flush();
    expect(r.e).toBeInstanceOf(ChatError);
    expect((r.e as ChatError).kind).toBe('locked');
  });

  it('abort → cancel sent, reject AbortError', async () => {
    const c = make();
    last().open();
    const ac = new AbortController();
    const r = settle(c.ask('s-1', 'q', undefined, ac.signal));
    ac.abort();
    await flush();
    expect(last().sent).toContainEqual({ t: 'cancel', id: 's-1' });
    expect((r.e as Error).name).toBe('AbortError');
    last().recv({ t: 'reply', id: 's-1', text: 'late' }); // ignored
  });

  it('an already aborted signal rejects without sending', async () => {
    const c = make();
    last().open();
    const ac = new AbortController();
    ac.abort();
    const r = settle(c.ask('s-1', 'q', undefined, ac.signal));
    await flush();
    expect((r.e as Error).name).toBe('AbortError');
    expect(last().sent).toEqual([{ t: 'ping' }]);
  });

  it('newChat sends new-chat; while down it is queued and goes before the re-sent ask', async () => {
    const c = make();
    last().open();
    await c.newChat();
    expect(last().sent).toContainEqual({ t: 'new-chat' });
    last().fail();
    void c.newChat();
    void c.newChat();
    const r = settle(c.ask('s-2', 'q'));
    await vi.advanceTimersByTimeAsync(1000);
    last().open();
    expect(last().sent).toEqual([{ t: 'ping' }, { t: 'new-chat' }, { t: 'ask', id: 's-2', text: 'q' }]);
    expect(r.done).toBe(false);
  });

  it('closed with 4000 (replaced by another client) → waits 5 s before reconnecting', async () => {
    make();
    last().open();
    const n = FakeWS.instances.length;
    last().fail(4000);
    await vi.advanceTimersByTimeAsync(4_999);
    expect(FakeWS.instances.length).toBe(n);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeWS.instances.length).toBe(n + 1);
  });

  it('no outcome 150 s after the ask was delivered → ChatError timeout and cancel sent', async () => {
    const c = make();
    last().open();
    const r = settle(c.ask('s-1', 'q'));
    await vi.advanceTimersByTimeAsync(149_900);
    expect(r.done).toBe(false);
    await vi.advanceTimersByTimeAsync(200);
    expect(r.e).toBeInstanceOf(ChatError);
    expect((r.e as ChatError).kind).toBe('timeout');
    expect(last().sent).toContainEqual({ t: 'cancel', id: 's-1' });
    last().recv({ t: 'reply', id: 's-1', text: 'late' }); // ignored
  });

  it('the 150 s limit is not restarted by a re-delivery after reconnect, and a reply clears it', async () => {
    const c = make();
    last().open();
    const r = settle(c.ask('s-1', 'q'));
    await vi.advanceTimersByTimeAsync(100_000);
    last().fail();
    await vi.advanceTimersByTimeAsync(1_000);
    last().open(); // re-delivered at 101 s
    await vi.advanceTimersByTimeAsync(48_800);
    expect(r.done).toBe(false);
    await vi.advanceTimersByTimeAsync(400); // 150 s since the first delivery
    expect((r.e as ChatError).kind).toBe('timeout');

    const r2 = settle(c.ask('s-2', 'q'));
    last().recv({ t: 'reply', id: 's-2', text: 'ok' });
    await vi.advanceTimersByTimeAsync(200_000);
    expect(r2.v).toBe('ok');
  });

  it('a new ask with the same id rejects the replaced promise with AbortError', async () => {
    const c = make();
    last().open();
    const first = settle(c.ask('s-1', 'q'));
    const second = settle(c.ask('s-1', 'q'));
    await flush();
    expect((first.e as Error).name).toBe('AbortError');
    expect(second.done).toBe(false);
    expect(last().sent).not.toContainEqual({ t: 'cancel', id: 's-1' });
    last().recv({ t: 'reply', id: 's-1', text: 'a' });
    await flush();
    expect(second.v).toBe('a');
  });

  it('close() stops reconnecting', async () => {
    const c = make();
    last().open();
    c.close();
    const n = FakeWS.instances.length;
    await vi.advanceTimersByTimeAsync(20_000);
    expect(FakeWS.instances.length).toBe(n);
    expect(c.status()).toBe('down');
  });
});

describe('promptFor', () => {
  it('the first question of a new chat gets FORMAT_HINT + "\\n\\n" + text', () => {
    expect(promptFor([{ role: 'user', content: '2+2' }])).toBe(FORMAT_HINT + '\n\n' + '2+2');
  });
  it('later questions do not', () => {
    expect(promptFor([
      { role: 'user', content: '2+2' },
      { role: 'assistant', content: '4' },
      { role: 'user', content: '3×3' },
    ])).toBe('3*3');
  });
  it('hint text', () => {
    expect(FORMAT_HINT).toBe('Отвечай по-русски, кратко, обычным текстом без markdown и LaTeX. Для примеров — первой строкой ответ, затем 1–3 шага.');
  });
});
