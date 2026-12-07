// inselhort: Anmeldesperre. Erscheint nur, wenn der Server eine Anmeldung verlangt.
import { useState } from 'react';
import { useT } from '../i18n';
import { fetchAuthStatus, loginWithPasskey, passkeysSupported, PasskeyError } from '../lib/passkey-api';

const SETTINGS_KEY = 'openjarvis-settings';

const field = {
  background: 'var(--color-bg-secondary)',
  color: 'var(--color-text)',
  border: '1px solid var(--color-border)',
};

export function PasskeyLogin() {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [showFallback, setShowFallback] = useState(false);
  const [key, setKey] = useState('');

  const signIn = async () => {
    if (!passkeysSupported()) {
      setError(t('auth.error.unsupported'));
      return;
    }
    setBusy(true);
    setError('');
    try {
      await loginWithPasskey();
      window.location.reload();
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

  // Recovery: store the key like the settings field, ask the server whether it
  // is accepted, and undo the change if it is not.
  const useKey = async () => {
    const trimmed = key.trim();
    if (!trimmed) return;
    const raw = localStorage.getItem(SETTINGS_KEY);
    const restore = () => {
      if (raw === null) localStorage.removeItem(SETTINGS_KEY);
      else localStorage.setItem(SETTINGS_KEY, raw);
    };
    setBusy(true);
    setError('');
    try {
      const parsed = raw ? JSON.parse(raw) : {};
      localStorage.setItem(SETTINGS_KEY, JSON.stringify({ ...parsed, apiKey: trimmed }));
      const status = await fetchAuthStatus();
      if (!status.authenticated) {
        restore();
        setError(t('auth.error.wrongKey'));
        return;
      }
      window.location.reload();
    } catch {
      restore();
      setError(t('auth.error.generic'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-6" style={{ background: 'var(--color-bg)' }}>
      <div className="w-full max-w-sm space-y-4">
        <h1 className="text-xl font-semibold" style={{ color: 'var(--color-text)' }}>{t('auth.login.title')}</h1>
        <p className="text-sm" style={{ color: 'var(--color-text-secondary, var(--color-text))' }}>{t('auth.login.intro')}</p>
        <button
          type="button"
          onClick={signIn}
          disabled={busy}
          className="w-full px-4 py-2 rounded-lg text-sm font-medium"
          style={{ background: 'var(--color-accent, #2563eb)', color: '#fff', opacity: busy ? 0.6 : 1 }}
        >
          {t('auth.login.passkey')}
        </button>
        {error && <p role="alert" className="text-sm text-red-500">{error}</p>}
        <div>
          <button type="button" onClick={() => setShowFallback((v) => !v)} className="text-sm underline" style={{ color: 'var(--color-text)' }}>
            {t('auth.login.fallbackToggle')}
          </button>
        </div>
        {showFallback && (
          <div className="space-y-2">
            <p className="text-xs" style={{ color: 'var(--color-text-secondary, var(--color-text))' }}>{t('auth.login.fallbackHint')}</p>
            <label className="block text-sm" style={{ color: 'var(--color-text)' }}>
              {t('auth.login.fallbackLabel')}
              <input
                type="password"
                autoComplete="off"
                value={key}
                onChange={(e) => setKey(e.target.value)}
                className="mt-1 w-full text-sm px-3 py-1.5 rounded-lg outline-none"
                style={field}
              />
            </label>
            <button
              type="button"
              onClick={useKey}
              disabled={busy || !key.trim()}
              className="px-4 py-1.5 rounded-lg text-sm"
              style={{ ...field, opacity: busy || !key.trim() ? 0.6 : 1 }}
            >
              {t('auth.login.fallbackSubmit')}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
