import { useEffect, useState } from 'react';

import {
  fetchGamification,
  runGamificationCheck,
  setGamificationEnabled,
  type GamificationStatus,
} from '../../lib/gamification-api';
import { useT, type TKey } from '../../i18n';

// Hortstand: zeigt nur belegte Prüfungen der Box. Abschaltbar, kein Tracking.
const MISSION_KEYS: Record<string, { title: TKey; hint: TKey }> = {
  passkey: { title: 'gamification.mission.passkey.title', hint: 'gamification.mission.passkey.hint' },
  schluessel: { title: 'gamification.mission.schluessel.title', hint: 'gamification.mission.schluessel.hint' },
  restore: { title: 'gamification.mission.restore.title', hint: 'gamification.mission.restore.hint' },
  notfall: { title: 'gamification.mission.notfall.title', hint: 'gamification.mission.notfall.hint' },
};

const BADGE_KEYS: Record<string, TKey> = {
  passkey: 'gamification.badge.passkey',
  restore: 'gamification.badge.restore',
  notfall: 'gamification.badge.notfall',
  hortmeister: 'gamification.badge.hortmeister',
};

const RUNNABLE = new Set(['restore', 'notfall']);

export function HortStand() {
  const t = useT();
  const [status, setStatus] = useState<GamificationStatus | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    fetchGamification()
      .then(setStatus)
      .catch(() => setError(t('gamification.error')));
    // Einmal beim Öffnen laden; t ist stabil für die Sitzung.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggle = async (enabled: boolean) => {
    try {
      setStatus(await setGamificationEnabled(enabled));
    } catch {
      setError(t('gamification.error'));
    }
  };

  const run = async (kind: 'restore' | 'notfall') => {
    setBusy(kind);
    try {
      setStatus(await runGamificationCheck(kind));
    } catch {
      setError(t('gamification.runError'));
    } finally {
      setBusy(null);
    }
  };

  const panelStyle = {
    background: 'var(--color-surface)',
    borderColor: 'var(--color-border)',
    color: 'var(--color-text)',
  };

  if (error && !status) {
    return <div className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>{error}</div>;
  }
  if (!status) {
    return <div className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>{t('gamification.loading')}</div>;
  }

  if (!status.enabled) {
    return (
      <div className="rounded-lg border p-4 text-sm flex items-center justify-between" style={panelStyle}>
        <span style={{ color: 'var(--color-text-secondary)' }}>{t('gamification.hidden')}</span>
        <button type="button" className="text-xs underline" onClick={() => toggle(true)}>
          {t('gamification.show')}
        </button>
      </div>
    );
  }

  const allPassed = status.pegel === 100;
  return (
    <section className="rounded-lg border p-4" style={panelStyle} aria-label={t('gamification.title')}>
      <header className="flex items-center justify-between mb-3">
        <div>
          <h2 className="text-sm font-semibold">{t('gamification.title')}</h2>
          <p className="text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
            {t('gamification.intro')}
          </p>
        </div>
        <button type="button" className="text-xs underline" onClick={() => toggle(false)}>
          {t('gamification.hide')}
        </button>
      </header>

      <div className="flex items-center gap-3 mb-4">
        <span className="text-xs w-14" style={{ color: 'var(--color-text-secondary)' }}>
          {t('gamification.pegel')} {status.pegel}%
        </span>
        <div className="flex-1 h-2 rounded-full overflow-hidden" style={{ background: 'var(--color-border)' }}>
          <div className="h-full" style={{ width: `${status.pegel}%`, background: 'var(--color-accent)' }} />
        </div>
      </div>

      <div className="mb-4">
        <div className="text-xs mb-2" style={{ color: 'var(--color-text-secondary)' }}>
          {t('gamification.island')}
        </div>
        <div className="flex items-end gap-2 h-14" aria-hidden="true">
          {status.insel.map((b) => (
            <div
              key={b.id}
              className="flex-1 rounded-t border"
              style={{
                height: b.built ? '100%' : '35%',
                borderStyle: b.built ? 'solid' : 'dashed',
                background: b.built ? 'var(--color-accent)' : 'transparent',
                borderColor: 'var(--color-border)',
              }}
            />
          ))}
        </div>
      </div>

      <div className="text-xs mb-1" style={{ color: 'var(--color-text-secondary)' }}>
        {t('gamification.missions')}
      </div>
      <ul className="divide-y mb-4" style={{ borderColor: 'var(--color-border)' }}>
        {status.missions.map((m) => {
          const keys = MISSION_KEYS[m.id];
          return (
            <li key={m.id} className="py-2 flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="text-sm">
                  {keys ? t(keys.title) : m.title}
                  <span className="ml-2 text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                    {m.passed ? t('gamification.passed') : t('gamification.open')}
                  </span>
                </div>
                <div className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                  {keys ? t(keys.hint) : m.hint}
                </div>
                <div className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                  {m.last_run
                    ? t('gamification.lastRun', { when: new Date(m.last_run).toLocaleString() })
                    : t('gamification.never')}
                </div>
              </div>
              {RUNNABLE.has(m.id) && (
                <button
                  type="button"
                  className="text-xs shrink-0 rounded border px-2 py-1"
                  disabled={busy !== null}
                  onClick={() => run(m.id as 'restore' | 'notfall')}
                >
                  {busy === m.id ? t('gamification.running') : t('gamification.run')}
                </button>
              )}
            </li>
          );
        })}
      </ul>

      <div className="text-xs mb-1" style={{ color: 'var(--color-text-secondary)' }}>
        {t('gamification.badges')}
      </div>
      <div className="flex flex-wrap gap-2">
        {status.badges.map((b) => (
          <span
            key={b.id}
            className="text-xs rounded-full border px-2 py-0.5"
            style={{
              borderColor: 'var(--color-border)',
              opacity: b.earned ? 1 : 0.5,
            }}
            title={b.id === 'hortmeister' ? t('gamification.siegelNote') : undefined}
          >
            {BADGE_KEYS[b.id] ? t(BADGE_KEYS[b.id]) : b.title}
            {' · '}
            {b.earned ? t('gamification.earned') : t('gamification.locked')}
          </span>
        ))}
      </div>
      {allPassed && (
        <p className="text-xs mt-3" style={{ color: 'var(--color-text-tertiary)' }}>
          {t('gamification.siegelNote')}
        </p>
      )}
      {error && (
        <p className="text-xs mt-3" style={{ color: 'var(--color-text-secondary)' }}>
          {error}
        </p>
      )}
    </section>
  );
}
