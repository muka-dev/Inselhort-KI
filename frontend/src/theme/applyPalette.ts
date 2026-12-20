import { PALETTES, type PaletteId, type PaletteMode } from './palettes';

export type ThemeChoice = 'light' | 'dark' | 'system';

export function resolveMode(theme: ThemeChoice): PaletteMode {
  if (theme === 'light' || theme === 'dark') return theme;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

// Setzt die Farb-Variablen der gewählten Palette auf <html>.
// Unbekannte Palette-IDs fallen auf InselHort zurück.
export function applyPalette(palette: PaletteId, theme: ThemeChoice): void {
  const entry = PALETTES[palette] ?? PALETTES.inselhort;
  const tokens = entry[resolveMode(theme)];
  const root = document.documentElement;
  for (const [name, value] of Object.entries(tokens)) {
    root.style.setProperty(`--color-${name}`, value);
  }
}
