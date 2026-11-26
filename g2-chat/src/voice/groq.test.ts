import { describe, it, expect, vi } from 'vitest';
import { transcribe } from './groq';
import { ChatError } from '../ai/errors';

const wav = new Blob([new Uint8Array(44)], { type: 'audio/wav' });
const ok = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe('transcribe', () => {
  it('posts multipart and trims text', async () => {
    const fetchFn = vi.fn(async () => ok({ text: ' 2 плюс 2 ' }));
    const t = await transcribe({ key: 'k', wav, fetchFn: fetchFn as unknown as typeof fetch });
    expect(t).toBe('2 плюс 2');
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('https://api.groq.com/openai/v1/audio/transcriptions');
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer k');
    const fd = init.body as FormData;
    expect(fd.get('model')).toBe('whisper-large-v3-turbo');
    expect(fd.get('language')).toBe('ru');
    expect((fd.get('file') as File).name).toBe('audio.wav');
  });

  it('maps errors', async () => {
    const run = (f: typeof fetch, key = 'k') => transcribe({ key, wav, fetchFn: f }).catch((e) => e);
    expect((await run((async () => ok({}, 401)) as typeof fetch)).kind).toBe('bad_key');
    expect((await run((async () => ok({}, 429)) as typeof fetch)).kind).toBe('rate_limit');
    expect((await run((async () => ok({}, 500)) as typeof fetch)).kind).toBe('network');
    expect((await run((async () => { throw new TypeError('x'); }) as typeof fetch)).kind).toBe('network');
    const f = vi.fn();
    const e = await run(f as unknown as typeof fetch, '');
    expect(e).toBeInstanceOf(ChatError);
    expect(e.kind).toBe('no_key');
    expect(f).not.toHaveBeenCalled();
  });

  it('surfaces caller abort as AbortError', async () => {
    const c = new AbortController();
    const f = (async (_u: string, init: RequestInit) => new Promise((_, rej) => {
      init.signal!.addEventListener('abort', () => rej(Object.assign(new Error('a'), { name: 'AbortError' })));
    })) as unknown as typeof fetch;
    const p = transcribe({ key: 'k', wav, fetchFn: f, signal: c.signal }).catch((e) => e);
    c.abort();
    const e = await p;
    expect(e.name).toBe('AbortError');
    expect(e).not.toBeInstanceOf(ChatError);
  });
});
