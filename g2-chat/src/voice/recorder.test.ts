import { describe, it, expect } from 'vitest';
import { PcmRecorder } from './recorder';

describe('PcmRecorder', () => {
  it('computes duration from bytes', () => {
    const r = new PcmRecorder();
    r.push(new Uint8Array(32000));
    expect(r.durationMs).toBe(1000);
    expect(r.isFull).toBe(false);
  });

  it('becomes full at 30s and ignores further pushes', () => {
    const r = new PcmRecorder();
    r.push(new Uint8Array(32000 * 30));
    expect(r.isFull).toBe(true);
    r.push(new Uint8Array(32000));
    expect(r.durationMs).toBe(30000);
  });

  it('truncates a push that would exceed the cap', () => {
    const r = new PcmRecorder();
    r.push(new Uint8Array(32000 * 29));
    r.push(new Uint8Array(32000 * 3));
    expect(r.durationMs).toBe(30000);
    expect(r.isFull).toBe(true);
  });

  it('builds a valid WAV', async () => {
    const r = new PcmRecorder();
    r.push(new Uint8Array(1000));
    const wav = r.toWav();
    expect(wav.size).toBe(1044);
    const buf = new DataView(await new Response(wav).arrayBuffer());
    const tag = (o: number) => String.fromCharCode(...[0, 1, 2, 3].map((i) => buf.getUint8(o + i)));
    expect(tag(0)).toBe('RIFF');
    expect(tag(8)).toBe('WAVE');
    expect(buf.getUint16(22, true)).toBe(1);
    expect(buf.getUint32(24, true)).toBe(16000);
    expect(buf.getUint16(34, true)).toBe(16);
    expect(buf.getUint32(40, true)).toBe(1000);
  });

  it('detects silence vs signal', () => {
    const z = new PcmRecorder();
    z.push(new Uint8Array(3200));
    expect(z.isSilent()).toBe(true);
    const s = new PcmRecorder();
    const b = new Int16Array(1600);
    for (let i = 0; i < b.length; i++) b[i] = Math.round(8000 * Math.sin(i / 5));
    s.push(new Uint8Array(b.buffer));
    expect(s.isSilent()).toBe(false);
  });

  it('reset clears data', () => {
    const r = new PcmRecorder();
    r.push(new Uint8Array(100));
    r.reset();
    expect(r.durationMs).toBe(0);
  });
});
