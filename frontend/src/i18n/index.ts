// InselHort i18n: schlank, ohne Fremdbibliothek.
// Quelle der Wahrheit für Schlüssel ist de (Deutsch = Standard der Box).
// en muss jeden Schlüssel aus de enthalten; das prüft TypeScript (Record<DeKey, string>)
// und der Test src/i18n/i18n.test.ts.
// Schlüssel sind flach und mit Bereichspräfix (z. B. "agents.title", "common.save").
// Platzhalter: "{name}" wird über t('key', { name }) ersetzt.

import { useSyncExternalStore } from 'react';

import deAgents from './resources/de/agents';
import deAnonymize from './resources/de/anonymize';
import deImages from './resources/de/images';
import deAuth from './resources/de/auth';
import deChat from './resources/de/chat';
import deCommon from './resources/de/common';
import deConnectors from './resources/de/connectors';
import deDatasources from './resources/de/datasources';
import deDesktop from './resources/de/desktop';
import deGamification from './resources/de/gamification';
import dePages from './resources/de/pages';
import deSettings from './resources/de/settings';

import enAgents from './resources/en/agents';
import enAnonymize from './resources/en/anonymize';
import enImages from './resources/en/images';
import enAuth from './resources/en/auth';
import enChat from './resources/en/chat';
import enCommon from './resources/en/common';
import enConnectors from './resources/en/connectors';
import enDatasources from './resources/en/datasources';
import enDesktop from './resources/en/desktop';
import enGamification from './resources/en/gamification';
import enPages from './resources/en/pages';
import enSettings from './resources/en/settings';

export const de = {
  ...deCommon,
  ...deAgents,
  ...deAnonymize,
  ...deImages,
  ...deAuth,
  ...deChat,
  ...deConnectors,
  ...deDatasources,
  ...deDesktop,
  ...deGamification,
  ...dePages,
  ...deSettings,
};

export type TKey = keyof typeof de;

const en: Record<TKey, string> = {
  ...enCommon,
  ...enAgents,
  ...enAnonymize,
  ...enImages,
  ...enAuth,
  ...enChat,
  ...enConnectors,
  ...enDatasources,
  ...enDesktop,
  ...enGamification,
  ...enPages,
  ...enSettings,
};

export type Locale = 'de' | 'en';
export const LOCALES: Locale[] = ['de', 'en'];
export const DEFAULT_LOCALE: Locale = 'de';
const STORAGE_KEY = 'inselhort-locale';

const dictionaries: Record<Locale, Record<string, string>> = { de, en };

function detectLocale(): Locale {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === 'de' || stored === 'en') return stored;
  } catch { /* kein Storage verfügbar */ }
  // Tests laufen auf Englisch, damit bestehende englische Testerwartungen gelten.
  if (import.meta.env.MODE === 'test') return 'en';
  const browser = (typeof navigator !== 'undefined' && navigator.language) || '';
  return browser.toLowerCase().startsWith('en') ? 'en' : DEFAULT_LOCALE;
}

let current: Locale = detectLocale();
const listeners = new Set<() => void>();

export function getLocale(): Locale {
  return current;
}

/** BCP-47-Tag für Intl und toLocaleString(), z. B. Datum und Zahlen. */
export function intlLocale(): string {
  return current === 'de' ? 'de-DE' : 'en-US';
}

export function setLocale(locale: Locale): void {
  if (locale === current) return;
  current = locale;
  try {
    localStorage.setItem(STORAGE_KEY, locale);
  } catch { /* ignorieren */ }
  if (typeof document !== 'undefined') document.documentElement.lang = locale;
  listeners.forEach((l) => l());
}

if (typeof document !== 'undefined') document.documentElement.lang = current;

/** Übersetzt einen Schlüssel in der aktuellen Sprache, mit Fallback auf Deutsch. */
export function t(key: TKey, vars?: Record<string, string | number>): string {
  const text = dictionaries[current][key] ?? de[key] ?? key;
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match,
  );
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Hook für Komponenten: rendert neu, wenn die Sprache wechselt. */
export function useT(): typeof t {
  useSyncExternalStore(subscribe, getLocale, getLocale);
  return t;
}

/** Hook: aktuelle Sprache und Umschalter. */
export function useLocale(): [Locale, (locale: Locale) => void] {
  const locale = useSyncExternalStore(subscribe, getLocale, getLocale);
  return [locale, setLocale];
}
