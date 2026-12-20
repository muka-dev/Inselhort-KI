import { describe, expect, it } from 'vitest';
import { PALETTES, type PaletteMode, type PaletteTokens } from './palettes';

function luminance(hex: string): number {
  const h = hex.replace('#', '');
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(h.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// Textpaare (WCAG AA: 4,5:1) und Flächen für Bedienelemente (3:1).
const TEXT_PAIRS: [string, string][] = [
  ['text', 'bg'],
  ['text', 'surface'],
  ['text-secondary', 'bg'],
  ['text-secondary', 'surface'],
  ['text-tertiary', 'surface'],
  ['text-tertiary', 'bg-secondary'],
  ['accent', 'surface'],
  ['accent-hover', 'surface'],
  ['user-bubble-text', 'user-bubble'],
  ['on-accent', 'accent'],
];

const UI_PAIRS: [string, string][] = [['input-border', 'surface']];

describe.each(Object.keys(PALETTES) as (keyof typeof PALETTES)[])('palette %s', (id) => {
  const modes: PaletteMode[] = ['light', 'dark'];
  for (const mode of modes) {
    it(`${mode}: text pairs meet WCAG AA 4.5:1`, () => {
      const tokens: PaletteTokens = PALETTES[id][mode];
      for (const [fg, bg] of TEXT_PAIRS) {
        expect(contrast(tokens[fg], tokens[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
      }
    });
    it(`${mode}: control borders meet 3:1`, () => {
      const tokens: PaletteTokens = PALETTES[id][mode];
      for (const [fg, bg] of UI_PAIRS) {
        expect(contrast(tokens[fg], tokens[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(3);
      }
    });
  }
});
