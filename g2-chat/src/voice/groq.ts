import { ChatError } from '../ai/errors';

const URL = 'https://api.groq.com/openai/v1/audio/transcriptions';

function abortError(): Error {
  const e = new Error('Aborted');
  e.name = 'AbortError';
  return e;
}

export async function transcribe(opts: {
  key: string; wav: Blob; fetchFn?: typeof fetch; signal?: AbortSignal;
}): Promise<string> {
  if (!opts.key) throw new ChatError('no_key');
  if (opts.signal?.aborted) throw abortError();
  const fetchFn = opts.fetchFn ?? fetch;
  const fd = new FormData();
  fd.append('model', 'whisper-large-v3-turbo');
  fd.append('language', 'ru');
  fd.append('file', opts.wav, 'audio.wav');

  let res: Response;
  try {
    res = await fetchFn(URL, {
      method: 'POST',
      headers: { Authorization: `Bearer ${opts.key}` },
      body: fd,
      signal: opts.signal,
    });
  } catch (e) {
    if (opts.signal?.aborted || (e as Error)?.name === 'AbortError') throw abortError();
    throw new ChatError('network');
  }
  if (res.status === 401 || res.status === 403) throw new ChatError('bad_key');
  if (res.status === 429) throw new ChatError('rate_limit');
  if (!res.ok) throw new ChatError('network');
  let data: { text?: string };
  try {
    data = await res.json();
  } catch {
    if (opts.signal?.aborted) throw abortError();
    throw new ChatError('network');
  }
  if (typeof data.text !== 'string') throw new ChatError('network');
  return data.text.trim();
}
