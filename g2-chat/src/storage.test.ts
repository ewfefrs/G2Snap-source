import { describe, it, expect } from 'vitest'
import { loadSettings, saveKeys, loadKeys, refreshKeys, loadChat, saveChat, type KV } from './storage'

function mem(init: Record<string, string> = {}, opts: { failReads?: boolean; rejectWrites?: boolean } = {}) {
  const data = { ...init }
  const writes: [string, string][] = []
  const kv: KV & { data: Record<string, string>; writes: [string, string][]; failReads: boolean; rejectWrites: boolean } = {
    data,
    writes,
    failReads: !!opts.failReads,
    rejectWrites: !!opts.rejectWrites,
    async getLocalStorage(k) {
      if (kv.failReads) throw new Error('bridge down')
      return data[k] ?? ''
    },
    async setLocalStorage(k, v) {
      if (kv.rejectWrites) return false
      writes.push([k, v])
      data[k] = v
      return true
    },
  }
  return kv
}

// an old record from the OpenRouter version: orKey and model are read harmlessly and ignored
const LEGACY = JSON.stringify({ orKey: 'or-1', groqKey: 'gq-1', model: 'google/gemma-4-31b-it:free' })

describe('settings', () => {
  it('round-trips the Groq key', async () => {
    const kv = mem()
    await saveKeys(kv, { groqKey: 'b' })
    expect(await loadSettings(kv)).toEqual({ groqKey: 'b' })
  })

  it('reads an old OpenRouter-era record: only the Groq key survives', async () => {
    const kv = mem({ 'g2chat.settings': LEGACY, 'g2chat.model': 'x' })
    expect(await loadSettings(kv)).toEqual({ groqKey: 'gq-1' })
    expect(await loadKeys(kv)).toEqual({ groqKey: 'gq-1' })
  })

  it('a rejected getLocalStorage during the glasses save path does not write keys', async () => {
    const kv = mem({ 'g2chat.settings': LEGACY }, { failReads: true })
    await saveChat(kv, [{ role: 'user', content: 'q' }])
    expect(kv.writes.some(([k]) => k === 'g2chat.settings')).toBe(false)
    kv.failReads = false
    expect((await loadSettings(kv)).groqKey).toBe('gq-1')
  })

  it('loadSettings is lenient: empty key on a failed read', async () => {
    expect(await loadSettings(mem({}, { failReads: true }))).toEqual({ groqKey: '' })
  })
})

describe('loadKeys / refreshKeys', () => {
  it('loadKeys throws on a bridge failure', async () => {
    await expect(loadKeys(mem({ 'g2chat.settings': LEGACY }, { failReads: true }))).rejects.toThrow()
  })
  it('loadKeys throws on corrupt JSON', async () => {
    await expect(loadKeys(mem({ 'g2chat.settings': '{oops' }))).rejects.toThrow()
  })
  it('refreshKeys returns stored keys', async () => {
    expect(await refreshKeys(mem({ 'g2chat.settings': LEGACY }), { groqKey: 'old' })).toEqual({ groqKey: 'gq-1' })
  })
  it('refreshKeys keeps the previous keys when the read fails', async () => {
    const prev = { groqKey: 'old-gq' }
    expect(await refreshKeys(mem({}, { failReads: true }), prev)).toEqual(prev)
    expect(await refreshKeys(mem({ 'g2chat.settings': '{oops' }), prev)).toEqual(prev)
  })
})

describe('chat', () => {
  it('round-trips and drops invalid entries', async () => {
    const kv = mem()
    await saveChat(kv, [{ role: 'user', content: 'q' }, { role: 'assistant', content: 'a' }])
    expect(await loadChat(kv)).toEqual([{ role: 'user', content: 'q' }, { role: 'assistant', content: 'a' }])
    kv.data['g2chat.chat'] = JSON.stringify([{ role: 'x', content: 1 }, { role: 'user', content: 'ok' }])
    expect(await loadChat(kv)).toEqual([{ role: 'user', content: 'ok' }])
  })
})

describe('saveKeys', () => {
  it('writes only the key record', async () => {
    const kv = mem({ 'g2chat.chat': '[]' })
    await saveKeys(kv, { groqKey: 'b' })
    expect(kv.writes.map(([k]) => k)).toEqual(['g2chat.settings'])
    expect(JSON.parse(kv.data['g2chat.settings'])).toEqual({ groqKey: 'b' })
  })
})

describe('rejected writes (setLocalStorage → false)', () => {
  it('saveKeys / saveChat throw', async () => {
    const kv = mem({}, { rejectWrites: true })
    await expect(saveKeys(kv, { groqKey: 'b' })).rejects.toThrow()
    await expect(saveChat(kv, [{ role: 'user', content: 'q' }])).rejects.toThrow()
  })
  it('the error never carries the key values', async () => {
    const kv = mem({}, { rejectWrites: true })
    const err = await saveKeys(kv, { groqKey: 'gsk-secret' }).catch((e: Error) => e)
    expect(String((err as Error).message)).not.toMatch(/secret/)
  })
})
