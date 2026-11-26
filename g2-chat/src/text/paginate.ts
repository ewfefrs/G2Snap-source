import { getTextWidth } from '@evenrealities/pretext';

export const LINE_HEIGHT = 27;
export const MAX_PAGE_CHARS = 1000;

export type Measure = (line: string) => number;

/** Split text into pages fitting box (px) and <= 1000 chars each. */
export function paginate(
  text: string,
  box: { width: number; height: number },
  measure: Measure = getTextWidth,
): string[] {
  if (text.trim() === '') return [''];
  const maxLines = Math.max(1, Math.floor(box.height / LINE_HEIGHT));
  const lines = wrap(text, box.width, measure);

  const pages: string[] = [];
  let cur: string[] = [];
  let chars = 0;
  const flush = () => {
    const p = cur.join('\n');
    if (p.trim() !== '') pages.push(p);
    cur = [];
    chars = 0;
  };
  for (const line of lines) {
    const add = line.length + (cur.length ? 1 : 0);
    if (cur.length >= maxLines || chars + add > MAX_PAGE_CHARS) flush();
    chars += line.length + (cur.length ? 1 : 0);
    cur.push(line);
  }
  flush();
  return pages.length ? pages : [''];
}

function wrap(text: string, width: number, measure: Measure): string[] {
  const out: string[] = [];
  for (const para of text.split('\n')) {
    if (para.trim() === '') {
      out.push('');
      continue;
    }
    let line = '';
    for (const word of para.split(/\s+/).filter(Boolean)) {
      const cand = line ? line + ' ' + word : word;
      if (measure(cand) <= width && cand.length <= MAX_PAGE_CHARS) {
        line = cand;
        continue;
      }
      if (line) out.push(line);
      line = '';
      // word on its own line; break by characters if too wide
      let chunk = '';
      for (const ch of Array.from(word)) {
        if (chunk && (measure(chunk + ch) > width || chunk.length + ch.length > MAX_PAGE_CHARS)) {
          out.push(chunk);
          chunk = ch;
        } else chunk += ch;
      }
      line = chunk;
    }
    if (line) out.push(line);
  }
  // drop leading/trailing blank lines
  while (out.length && out[0] === '') out.shift();
  while (out.length && out[out.length - 1] === '') out.pop();
  return out;
}
