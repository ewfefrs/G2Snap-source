import { describe, it, expect } from 'vitest';
import { toModelMath, stripMarkdown } from './sanitize';

describe('toModelMath', () => {
  it('replaces math symbols', () => {
    expect(toModelMath('125×48÷2−√9')).toBe('125*48/2-sqrt9');
  });
});

describe('stripMarkdown', () => {
  it('strips bold and inline math', () => {
    expect(stripMarkdown('**Ответ:** $6000$')).toBe('Ответ: 6000');
  });
  it('converts frac', () => {
    expect(stripMarkdown('\\frac{1}{2}')).toBe('1/2');
  });
  it('strips heading, keeps numbered list', () => {
    expect(stripMarkdown('# Шаги\n1. a')).toBe('Шаги\n1. a');
  });
  it('keeps code block content, converts bullets and \cdot', () => {
    expect(stripMarkdown('```js\nx=1\n```\n* a\n• b\n2 \\cdot 3 and `y`')).toBe('x=1\n- a\n- b\n2 * 3 and y');
  });
});

describe('stripMarkdown: LaTeX', () => {
  const cases: [string, string][] = [
    [String.raw`\(\sqrt{x}\)`, '√(x)'],
    [String.raw`\frac{\frac{1}{2}}{3}`, '(1/2)/3'],
    [String.raw`\frac{1+2}{3}`, '(1+2)/3'],
    [String.raw`\dfrac{a}{b+c}`, 'a/(b+c)'],
    [String.raw`\sqrt{\frac{1}{4}}`, '√(1/4)'],
    [String.raw`\boxed{6000}`, '6000'],
    [String.raw`\boxed{\frac{1}{2}}`, '1/2'],
    [String.raw`x^{2} \approx 4 \pm 1`, 'x^2 ~ 4 +- 1'],
    [String.raw`x^{n+1}`, 'x^(n+1)'],
    [String.raw`5 \text{км}`, '5 км'],
    [String.raw`\mathrm{a} + \mathbf{b}`, 'a + b'],
    [String.raw`\left( x \right)`, '(x)'],
    [String.raw`\[ 125 \times 48 \]`, '125 × 48'],
    [String.raw`6 \div 2 \cdot 3`, '6 ÷ 2 * 3'],
    [String.raw`a \le b \ge c \ne d \to e`, 'a <= b >= c != d -> e'],
    [String.raw`a \leq b \geq c \neq d`, 'a <= b >= c != d'],
    [String.raw`\alpha{1} = 2`, '1 = 2'],
    [String.raw`2\times3 = 6`, '2×3 = 6'],
    [String.raw`125\cdot4`, '125*4'],
    [String.raw`8\div2\le5`, '8÷2<=5'],
    [String.raw`\frac12`, '1/2'],
    [String.raw`\frac{1}2`, '1/2'],
    [String.raw`\frac1{2}`, '1/2'],
    [String.raw`\frac{1+x}2`, '(1+x)/2'],
    [String.raw`2\pi r`, '2pi r'],
    [String.raw`x \to \infty`, 'x -> inf'],
    [String.raw`x \in \mathbb{R}`, 'x in R'],
    [String.raw`\sqrt[3]{8}`, '3√(8)'],
    ['$x^2$ и $$y$$', 'x^2 и y'],
    ['Ответ: $6000$', 'Ответ: 6000'],
    ['$5 и $10', '$5 и $10'],
    ['стоит $5.', 'стоит $5.'],
  ];
  for (const [inp, out] of cases) {
    it(`${inp} -> ${out}`, () => expect(stripMarkdown(inp)).toBe(out));
  }
});

describe('stripMarkdown: markdown', () => {
  const cases: [string, string][] = [
    ['*italic* слово', 'italic слово'],
    ['это *курсив*.', 'это курсив.'],
    ['_italic_', 'italic'],
    ['2*3*4', '2*3*4'],
    ['(2)*(3)*(4)', '(2)*(3)*(4)'],
    ['(*курсив*)', '(курсив)'],
    ['|x| = 5', '|x| = 5'],
    ['a | b', 'a | b'],
    ['snake_case_name', 'snake_case_name'],
    ['[link](https://x.y/z)', 'link'],
    ['~~x~~ y', 'x y'],
    ['> quote\n>> deep', 'quote\ndeep'],
    ['x > 5', 'x > 5'],
    ['| a | b |\n|---|:---:|\n| 1 | 2 |', 'a  b\n1  2'],
    ['  padded  \n\tline ', 'padded\nline'],
  ];
  for (const [inp, out] of cases) {
    it(`${JSON.stringify(inp)} -> ${JSON.stringify(out)}`, () => expect(stripMarkdown(inp)).toBe(out));
  }
  it('code keeps braces and backslashes', () => {
    expect(stripMarkdown(String.raw`код: ` + '```\nif (a) { b }\n```\nи `\\n{x}`')).toBe('код: if (a) { b }\nи \\n{x}');
  });
});
