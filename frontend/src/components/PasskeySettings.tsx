// inselhort: Passkeys einrichten, auflisten und entfernen (Einstellungen).
import { useCallback, useEffect, useState } from 'react';
import { useT } from '../i18n';
import {
  fetchAuthStatus,
  listPasskeys,
  logoutSession,
  PasskeyError,
  registerPasskey,
  removePasskey,
  SESSION_KEY,
  type AuthStatus,
  type PasskeyInfo,
} from '../lib/passkey-api';

const field = {
  background: 'var(--color-bg-secondary)',
  color: 'var(--color-text)',
  border: '1px solid var(--color-border)',
};

export function PasskeySettings() {
  const t = useT();
  const [status, setStatus] = useState<AuthStatus | null>(null);
  const [passkeys, setPasskeys] = useState<PasskeyInfo[]>([]);
  const [label, setLabel] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      const s = await fetchAuthStatus();
      setStatus(s);
      if (s.passkeys_enabled && s.authenticated) setPasskeys(await listPasskeys());
    } catch {
      setStatus(null);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError('');
    try {
      await action();
      await load();
    } catch (err) {
      const cancelled = err instanceof Error && err.name === 'NotAllowedError';
      setError(
        cancelled ? t('auth.error.cancelled')
          : err instanceof PasskeyError && err.detail ? err.detail
          : t('auth.error.generic'),
      );
    } finally {
      setBusy(false);
    }
  };

  if (!status) return null;
  const hasSession = !!localStorage.getItem(SESSION_KEY);

  return (
    <div className="mt-6 space-y-3">
      <p className="text-xs" style={{ color: 'var(--color-text-secondary, var(--color-text))' }}>{t('auth.settings.description')}</p>
      {!status.passkeys_enabled && <p className="text-xs">{t('auth.settings.disabled')}</p>}
      {status.passkeys_enabled && !status.api_key_set && <p className="text-xs text-amber-600">{t('auth.settings.needKey')}</p>}
      {status.passkeys_enabled && status.authenticated && (
        <>
          {passkeys.length === 0 && <p className="text-xs">{t('auth.settings.none')}</p>}
          <ul className="space-y-2">
            {passkeys.map((p) => (
              <li key={p.id} className="flex items-center justify-between text-sm" style={{ color: 'var(--color-text)' }}>
                <span>{p.label} <span className="text-xs opacity-70">({t('auth.settings.createdAt', { date: p.created })})</span></span>
                <button type="button" disabled={busy} onClick={() => run(() => removePasskey(p.id))} className="text-xs underline">
                  {t('auth.settings.remove')}
                </button>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <input
              type="text"
              value={label}
              placeholder={t('auth.settings.labelPlaceholder')}
              onChange={(e) => setLabel(e.target.value)}
              className="text-sm px-3 py-1.5 rounded-lg outline-none flex-1"
              style={field}
            />
            <button
              type="button"
              disabled={busy || !status.api_key_set}
              onClick={() => run(async () => { await registerPasskey(label.trim() || 'Passkey'); setLabel(''); })}
              className="text-sm px-3 py-1.5 rounded-lg"
              style={{ ...field, opacity: busy ? 0.6 : 1 }}
            >
              {busy ? t('auth.settings.adding') : t('auth.settings.add')}
            </button>
          </div>
        </>
      )}
      {error && <p role="alert" className="text-sm text-red-500">{error}</p>}
      {hasSession && (
        <button type="button" onClick={() => run(logoutSession)} className="text-xs underline">
          {t('auth.settings.logout')}
        </button>
      )}
    </div>
  );
}
