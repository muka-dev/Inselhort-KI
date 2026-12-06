import { useLocale, useT, type Locale } from '../i18n';

// Native names stay in their own language, so a user can always find their language.
const NAMES: Record<Locale, string> = { de: 'Deutsch', en: 'English' };

export function LanguageSwitcher({ className }: { className?: string }) {
  const t = useT();
  const [locale, setLocale] = useLocale();
  return (
    <label className={className}>
      <span className="sr-only">{t('common.language')}</span>
      <select
        value={locale}
        onChange={(e) => setLocale(e.target.value as Locale)}
        aria-label={t('common.language')}
        className="rounded-md border px-2 py-1 text-sm"
        style={{ background: 'var(--color-bg-secondary)', borderColor: 'var(--color-border)', color: 'var(--color-text)' }}
      >
        {(Object.keys(NAMES) as Locale[]).map((l) => (
          <option key={l} value={l}>{NAMES[l]}</option>
        ))}
      </select>
    </label>
  );
}
