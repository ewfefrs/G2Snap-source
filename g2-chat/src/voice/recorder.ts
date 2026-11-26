const SAMPLE_RATE = 16000;
const BYTES_PER_MS = 32; // 16 kHz * 2 bytes, mono

export class PcmRecorder {
  private chunks: Uint8Array[] = [];
  private bytes = 0;
  private readonly maxBytes: number;

  constructor(maxMs = 30_000) {
    // keep an even byte count so samples are never split
    this.maxBytes = Math.floor(maxMs * BYTES_PER_MS / 2) * 2;
  }

  push(chunk: Uint8Array): void {
    const room = this.maxBytes - this.bytes;
    if (room <= 0 || chunk.length === 0) return;
    const part = chunk.length > room ? chunk.slice(0, room) : chunk.slice();
    this.chunks.push(part);
    this.bytes += part.length;
  }

  get durationMs(): number { return this.bytes / BYTES_PER_MS; }
  get isFull(): boolean { return this.bytes >= this.maxBytes; }

  private pcm(): Uint8Array<ArrayBuffer> {
    const out = new Uint8Array(new ArrayBuffer(this.bytes));
    let o = 0;
    for (const c of this.chunks) { out.set(c, o); o += c.length; }
    return out;
  }

  toWav(): Blob {
    const data = this.pcm();
    const h = new DataView(new ArrayBuffer(44));
    const str = (o: number, s: string) => { for (let i = 0; i < s.length; i++) h.setUint8(o + i, s.charCodeAt(i)); };
    str(0, 'RIFF');
    h.setUint32(4, 36 + data.length, true);
    str(8, 'WAVE');
    str(12, 'fmt ');
    h.setUint32(16, 16, true);
    h.setUint16(20, 1, true);
    h.setUint16(22, 1, true);
    h.setUint32(24, SAMPLE_RATE, true);
    h.setUint32(28, SAMPLE_RATE * 2, true);
    h.setUint16(32, 2, true);
    h.setUint16(34, 16, true);
    str(36, 'data');
    h.setUint32(40, data.length, true);
    return new Blob([h.buffer, data], { type: 'audio/wav' });
  }

  isSilent(threshold = 500): boolean {
    const d = this.pcm();
    const v = new DataView(d.buffer);
    for (let i = 0; i + 1 < d.length; i += 2) {
      if (Math.abs(v.getInt16(i, true)) >= threshold) return false;
    }
    return true;
  }

  reset(): void { this.chunks = []; this.bytes = 0; }
}
