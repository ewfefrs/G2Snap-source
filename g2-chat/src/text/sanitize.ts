export function toModelMath(s: string): string {
  return s.replace(/×/g, '*').replace(/÷/g, '/').replace(/√/g, 'sqrt').replace(/−/g, '-');
}

// Only Cyrillic, digits, × ÷ √ − ● are confirmed to render on the glasses — everything else is ASCII.
// `(?![a-zA-Z])`, not `\b`: commands are often glued to digits (`2\times3`).
const SYMBOLS: [RegExp, string][] = [
  [/\\times(?![a-zA-Z])/g, '×'],
  [/\\div(?![a-zA-Z])/g, '÷'],
  [/\\cdot(?![a-zA-Z])/g, '*'],
  [/\\approx(?![a-zA-Z])/g, '~'],
  [/\\pm(?![a-zA-Z])/g, '+-'],
  [/\\(?:leq|le)(?![a-zA-Z])/g, '<='],
  [/\\(?:geq|ge)(?![a-zA-Z])/g, '>='],
  [/\\(?:neq|ne)(?![a-zA-Z])/g, '!='],
  [/\\(?:to|rightarrow)(?![a-zA-Z])/g, '->'],
  [/\\pi(?![a-zA-Z])/g, 'pi'],
  [/\\infty(?![a-zA-Z])/g, 'inf'],
  [/\\in(?![a-zA-Z])/g, 'in'],
];

/** Leave simple terms bare; bracket compound ones: `1+2` → `(1+2)`. */
function group(x: string): string {
  const t = x.trim();
  if (/^[\p{L}\p{N}.,]+$/u.test(t) || /^√?\([^()]*\)$/.test(t)) return t;
  return `(${t})`;
}

function latex(s: string): string {
  let t = s;
  // display / inline delimiters
  t = t.replace(/\\[()[\]]/g, '');
  t = t.replace(/(?<!\\)\$\$([\s\S]*?)\$\$/g, '$1');
  // `$…$` is math only when it hugs its content and isn't followed by a digit — so `$5 и $10` stays
  t = t.replace(/(?<!\\)\$(?=\S)([^$\n]*?\S)\$(?!\d)/g, '$1');
  t = t.replace(/\\(?:begin|end)\{[^{}]*\}/g, '');
  t = t.replace(/\\left\s*\\?([([|.])\s*/g, (_m, d: string) => (d === '.' ? '' : d));
  t = t.replace(/\s*\\right\s*\\?([)\]|.])/g, (_m, d: string) => (d === '.' ? '' : d));
  // brace commands, innermost first
  for (let prev = ''; prev !== t; ) {
    prev = t;
    // each argument is `{…}` or, TeX-style, one digit/letter: `\frac12`, `\frac{1}2`, `\frac1{2}`
    t = t.replace(
      /\\[dt]?frac\s*(?:\{([^{}]*)\}|([0-9a-zA-Z]))\s*(?:\{([^{}]*)\}|([0-9a-zA-Z]))/g,
      (_m, a1: string | undefined, a2: string | undefined, b1: string | undefined, b2: string | undefined) =>
        `${group(a1 ?? a2 ?? '')}/${group(b1 ?? b2 ?? '')}`,
    );
    t = t.replace(/\\sqrt\[([^\]{}]*)\]\{([^{}]*)\}/g, (_m, n: string, a: string) => `${n.trim()}√(${a.trim()})`);
    t = t.replace(/\\sqrt\{([^{}]*)\}/g, (_m, a: string) => `√(${a.trim()})`);
    t = t.replace(/\\(?:boxed|text|textbf|textit|mathrm|mathbf|mathit|mathbb|mathcal|operatorname|mbox)\{([^{}]*)\}/g, '$1');
    t = t.replace(/([\^_])\{([^{}]*)\}/g, (_m, op: string, a: string) => op + group(a));
  }
  for (const [re, to] of SYMBOLS) t = t.replace(re, to);
  t = t.replace(/\\\\/g, '\n');
  t = t.replace(/\\[,;:! ]/g, ' ');
  t = t.replace(/\\[a-zA-Z]+/g, '');
  t = t.replace(/\\([{}%$&#_])/g, '$1');
  t = t.replace(/[{}]/g, '');
  return t;
}

function markdown(s: string): string {
  let t = s;
  // headings
  t = t.replace(/^[ \t]{0,3}#{1,6}[ \t]+/gm, '');
  // blockquotes
  t = t.replace(/^[ \t]*(?:>[ \t]?)+/gm, '');
  // tables: drop separator rows, pipes → spaces
  t = t
    .split('\n')
    .filter((l) => !(l.includes('|') && l.includes('-') && /^[\s|:-]+$/.test(l)))
    .map((l) => (/^\s*\|.*\|\s*$/.test(l) ? l.replace(/\|/g, ' ').trim().replace(/\s{2,}/g, '  ') : l))
    .join('\n');
  // images / links
  t = t.replace(/!?\[([^\]\n]*)\]\([^)\n]*\)/g, '$1');
  // bold / underline-bold / strike
  t = t.replace(/\*\*([^*]+)\*\*/g, '$1').replace(/__([^_]+)__/g, '$1');
  t = t.replace(/~~([^~]*)~~/g, '$1');
  // italic only between whitespace / opening and closing punctuation,
  // so `2*3*4`, `(2)*(3)*(4)` and `snake_case` survive
  t = t.replace(/(^|[\s(["'«])\*(?=\S)([^*\n]*?\S)\*(?=$|[\s.,!?:;)\]"'»])/gmu, '$1$2');
  t = t.replace(/(^|[\s(["'«])_(?=\S)([^_\n]*?\S)_(?=$|[\s.,!?:;)\]"'»])/gmu, '$1$2');
  // bullets
  t = t.replace(/^([ \t]*)[*+•-][ \t]+/gm, '$1- ');
  return t;
}

export function stripMarkdown(s: string): string {
  // code is kept verbatim: park it behind placeholders while the rest is cleaned
  const code: string[] = [];
  const park = (c: string) => `\u0000${code.push(c) - 1}\u0000`;
  let t = s.replace(/```[^\n]*\n?([\s\S]*?)```/g, (_m, c: string) => park(c.replace(/\n$/, '')));
  t = t.replace(/`([^`\n]*)`/g, (_m, c: string) => park(c));
  t = markdown(latex(t));
  t = t
    .split('\n')
    .map((l) => l.trim())
    .join('\n');
  return t.replace(/\u0000(\d+)\u0000/g, (_m, i: string) => code[Number(i)]);
}
