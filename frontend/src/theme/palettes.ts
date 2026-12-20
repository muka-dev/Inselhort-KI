// Farbschemata (Paletten). Jede Palette setzt nur die Farb-Variablen, die
// sich vom Standard in index.css unterscheiden. Layout, Schriften und
// Komponenten bleiben unangetastet, damit Upstream-Merges einfach bleiben.
//
// Werte sind WCAG-AA-geprüft (Text 4.5:1, Nicht-Text 3:1). Amber
// ist nur Fläche mit dunklem Text, nie Textfarbe auf Weiß.

export type PaletteId = 'inselhort' | 'bhakta';

export type PaletteMode = 'light' | 'dark';

export type PaletteTokens = Record<string, string>;

// Farben aus dem Schild-Logo (frontend/public/brand, PR 26):
// Petrol #0f4c5c, Tiefblau #072730, Amber #f2a900, Hell #eef3f3.
const inselhortLight: PaletteTokens = {
  'bg': '#f4f7f7',
  'bg-secondary': '#e8eeee',
  'bg-tertiary': '#d9e3e4',
  'surface': '#ffffff',
  'sidebar': 'rgba(244, 247, 247, 0.85)',
  'border': 'rgba(7, 39, 48, 0.10)',
  'border-subtle': 'rgba(7, 39, 48, 0.05)',
  'text': '#072730',
  'text-secondary': '#3d5c66',
  'text-tertiary': '#4a6870',
  'text-inverse': '#eef3f3',
  'accent': '#0f4c5c',
  'accent-hover': '#0a3a47',
  'accent-subtle': 'rgba(15, 76, 92, 0.08)',
  'accent-glow': 'rgba(15, 76, 92, 0.25)',
  'accent-amber': '#f2a900',
  'accent-amber-hover': '#b07800',
  'code-bg': '#e8eeee',
  'input-bg': '#ffffff',
  'input-border': '#7f979d',
  'user-bubble': '#0f4c5c',
  'user-bubble-text': '#ffffff',
  'on-accent': '#ffffff',
  'disabled-bg': '#d9e3e4',
};

const inselhortDark: PaletteTokens = {
  'bg': '#072730',
  'bg-secondary': '#0b313b',
  'bg-tertiary': '#123d48',
  'surface': '#0b313b',
  'sidebar': 'rgba(7, 39, 48, 0.8)',
  'border': 'rgba(238, 243, 243, 0.10)',
  'border-subtle': 'rgba(238, 243, 243, 0.05)',
  'text': '#eef3f3',
  'text-secondary': '#a8c0c6',
  'text-tertiary': '#8aa3aa',
  'text-inverse': '#072730',
  'accent': '#6cc3d4',
  'accent-hover': '#92d6e3',
  'accent-subtle': 'rgba(108, 195, 212, 0.12)',
  'accent-glow': 'rgba(108, 195, 212, 0.3)',
  'accent-amber': '#f2a900',
  'accent-amber-hover': '#ffbf33',
  'code-bg': '#0b313b',
  'input-bg': '#0b313b',
  'input-border': '#5b8590',
  'user-bubble': '#1d6b7d',
  'user-bubble-text': '#ffffff',
  'on-accent': '#072730',
  'disabled-bg': '#123d48',
};

// Bhakta Solutions: Farben aus dem Screenshot der Website (Schwarz #0a0a0a,
// Orange #ff6a00, Weiß). Aus einem Screenshot abgelesen, nicht vom Markenhandbuch.
// Orange als Text auf Weiß ist zu hell, daher dunkleres Orange für Schrift.
const bhaktaLight: PaletteTokens = {
  'bg': '#f3f3f3',
  'bg-secondary': '#e8e8e8',
  'bg-tertiary': '#d9d9d9',
  'surface': '#ffffff',
  'sidebar': 'rgba(243, 243, 243, 0.85)',
  'border': 'rgba(10, 10, 10, 0.10)',
  'border-subtle': 'rgba(10, 10, 10, 0.05)',
  'text': '#0a0a0a',
  'text-secondary': '#4a4a4a',
  'text-tertiary': '#5c5c5c',
  'text-inverse': '#f5f5f5',
  'accent': '#b84a00',
  'accent-hover': '#8f3a00',
  'accent-subtle': 'rgba(255, 106, 0, 0.10)',
  'accent-glow': 'rgba(255, 106, 0, 0.30)',
  'accent-amber': '#ff6a00',
  'accent-amber-hover': '#e85d00',
  'code-bg': '#e8e8e8',
  'input-bg': '#ffffff',
  'input-border': '#7a7a7a',
  'user-bubble': '#ff6a00',
  'user-bubble-text': '#0a0a0a',
  'on-accent': '#ffffff',
  'disabled-bg': '#d9d9d9',
};

const bhaktaDark: PaletteTokens = {
  'bg': '#0a0a0a',
  'bg-secondary': '#161616',
  'bg-tertiary': '#1c1c1c',
  'surface': '#161616',
  'sidebar': 'rgba(10, 10, 10, 0.8)',
  'border': 'rgba(245, 245, 245, 0.10)',
  'border-subtle': 'rgba(245, 245, 245, 0.05)',
  'text': '#f5f5f5',
  'text-secondary': '#b5b5b5',
  'text-tertiary': '#9a9a9a',
  'text-inverse': '#0a0a0a',
  'accent': '#ff8a33',
  'accent-hover': '#ffa766',
  'accent-subtle': 'rgba(255, 106, 0, 0.14)',
  'accent-glow': 'rgba(255, 106, 0, 0.30)',
  'accent-amber': '#ff6a00',
  'accent-amber-hover': '#ff8a33',
  'code-bg': '#161616',
  'input-bg': '#161616',
  'input-border': '#6b6b6b',
  'user-bubble': '#ff6a00',
  'user-bubble-text': '#0a0a0a',
  'on-accent': '#0a0a0a',
  'disabled-bg': '#1c1c1c',
};

export const PALETTES: Record<PaletteId, { label: string; light: PaletteTokens; dark: PaletteTokens }> = {
  inselhort: { label: 'InselHort', light: inselhortLight, dark: inselhortDark },
  bhakta: { label: 'Bhakta', light: bhaktaLight, dark: bhaktaDark },
};

export const PALETTE_IDS = Object.keys(PALETTES) as PaletteId[];
