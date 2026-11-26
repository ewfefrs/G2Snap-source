import { describe, it, expect } from 'vitest';
import { paginate } from './paginate';

const BOX = { width: 576, height: 248 };

function makeText(): string {
  const words = ['привет', 'мир', 'ответ', 'решение', 'число', 'сумма', 'и', 'в'];
  const out: string[] = [];
  let len = 0;
  let i = 0;
  while (len < 5000) {
    const w = i % 17 === 16 ? 'ы'.repeat(300) : words[i % words.length];
    out.push(w);
    len += w.length + 1;
    i++;
  }
  return out.join(' ').slice(0, 5000);
}

describe('paginate', () => {
  it('returns [""] for empty text', () => {
    expect(paginate('', BOX)).toEqual(['']);
  });
  it('pages are non-empty, <=1000 chars, and rejoin to the original', () => {
    const text = makeText();
    const pages = paginate(text, BOX);
    expect(pages.length).toBeGreaterThan(1);
    for (const p of pages) {
      expect(p.length).toBeGreaterThan(0);
      expect(p.length).toBeLessThanOrEqual(1000);
    }
    expect(pages.join('').replace(/\s+/g, '')).toBe(text.replace(/\s+/g, ''));
  });
  it('respects line count per page with a custom measure', () => {
    const pages = paginate('a b c d e f g h', { width: 10, height: 54 }, (s) => s.length * 5);
    for (const p of pages) expect(p.split('\n').length).toBeLessThanOrEqual(2);
  });
});
