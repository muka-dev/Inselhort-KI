import { useState } from 'react';
import { useLocale, useT, type Locale } from '../i18n';

// Native names stay in their own language, so a user can always find their language.
const NAMES: Record<Locale, string> = { de: 'Deutsch', en: 'English' };

// Weitere Sprachen: noch nicht im Image, werden erst auf Anfrage übersetzt.
export const REQUESTABLE_LANGUAGES: Record<string, string> = {
  fr: 'Français',
  it: 'Italiano',
};

const QUEUE_KEY = 'inselhort-lang-requests';

function readQueue(): string[] {
  try {
    return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]');
  } catch {
    return [];
  }
}

function queueRequest(code: string): string[] {
  const next = Array.from(new Set([...readQueue(), code]));
  try {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(next));
  } catch { /* kein Storage */ }
  return next;
}

export function LanguageSwitcher({ className }: { className?: string }) {
  const t = useT();
  const [locale, setLocale] = useLocale();
  const [queued, setQueued] = useState<string[]>(readQueue);
  const [note, setNote] = useState(false);

  return (
    <label className={className}>
      <span className="sr-only">{t('common.language')}</span>
      <select
        value={locale}
        onChange={(e) => {
          const v = e.target.value;
          if (v in REQUESTABLE_LANGUAGES) {
            setQueued(queueRequest(v));
            setNote(true);
            return;
          }
          setNote(false);
          setLocale(v as Locale);
        }}
        aria-label={t('common.language')}
        className="rounded-md border px-2 py-1 text-sm"
        style={{ background: 'var(--color-bg-secondary)', borderColor: 'var(--color-border)', color: 'var(--color-text)' }}
      >
        {(Object.keys(NAMES) as Locale[]).map((l) => (
          <option key={l} value={l}>{NAMES[l]}</option>
        ))}
        {Object.entries(REQUESTABLE_LANGUAGES).map(([code, name]) => (
          <option key={code} value={code}>
            {queued.includes(code) ? `${name} (${t('common.lang.onRequest')}, ${t('common.lang.queued')})` : `${name} (${t('common.lang.onRequest')})`}
          </option>
        ))}
      </select>
      {note && (
        <span className="block text-xs mt-1" style={{ color: 'var(--color-text-tertiary)' }}>
          {t('common.lang.requested')}
        </span>
      )}
    </label>
  );
}
