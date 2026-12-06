// inselhort: zentrale Marken-Konfiguration. Anzeigename per VITE_BRAND_NAME überschreibbar.
export const BRAND_NAME: string =
  (import.meta.env.VITE_BRAND_NAME as string | undefined) || 'InselHort';

// Cloud-/Fremdanbieter-Datenquellen sind standardmäßig ausgeblendet (offline-first).
// Mit VITE_SHOW_CLOUD_SOURCES=1 wieder sichtbar.
export const SHOW_CLOUD_SOURCES: boolean =
  (import.meta.env.VITE_SHOW_CLOUD_SOURCES as string | undefined) === '1';

// Lokale bzw. netzinterne Quellen (immer sichtbar).
const LOCAL_SOURCES = new Set(['upload', 'obsidian', 'folder', 'imap']);

export function isSourceVisible(connectorId: string): boolean {
  return (
    SHOW_CLOUD_SOURCES ||
    LOCAL_SOURCES.has(connectorId) ||
    connectorId.startsWith('folder-')
  );
}

// Reine Internetquellen ohne eigene Daten: immer ausgeblendet (auch wenn "verbunden"),
// außer mit VITE_SHOW_CLOUD_SOURCES=1.
const INTERNET_ONLY_SOURCES = new Set(['hackernews']);

export function isSourceHidden(connectorId: string): boolean {
  return !SHOW_CLOUD_SOURCES && INTERNET_ONLY_SOURCES.has(connectorId);
}
