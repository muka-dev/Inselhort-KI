import { useState } from 'react';
import { BrandLogo } from '../components/BrandLogo';
import { login, LoginError, FAIL_MESSAGE } from '../lib/session';

const inputStyle = {
  background: 'var(--color-bg-secondary)',
  border: '1px solid var(--color-border)',
  color: 'var(--color-text)',
} as const;

export function LoginPage() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await login(username.trim(), password, code);
      // Vollständiges Neuladen: alle Abfragen laufen danach mit Sitzung.
      window.location.assign('/');
    } catch (err) {
      setError(err instanceof LoginError ? err.message : FAIL_MESSAGE);
      setPassword('');
      setCode('');
      setBusy(false);
    }
  };

  return (
    <div className="h-full w-full flex items-center justify-center p-6">
      <form
        onSubmit={submit}
        className="w-full max-w-sm flex flex-col gap-4 p-6 rounded-xl"
        style={{ background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}
      >
        <BrandLogo height={28} className="justify-center" />
        <h1 className="text-lg font-semibold text-center" style={{ color: 'var(--color-text)' }}>
          Anmelden
        </h1>

        <label className="flex flex-col gap-1 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
          Benutzer
          <input
            type="text"
            name="username"
            autoComplete="username"
            autoFocus
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            className="px-3 py-2 rounded-lg outline-none"
            style={inputStyle}
          />
        </label>

        <label className="flex flex-col gap-1 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
          Passwort
          <input
            type="password"
            name="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="px-3 py-2 rounded-lg outline-none"
            style={inputStyle}
          />
        </label>

        <label className="flex flex-col gap-1 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
          2FA-Code oder Wiederherstellungscode
          <input
            type="text"
            name="code"
            inputMode="text"
            autoComplete="one-time-code"
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
            className="px-3 py-2 rounded-lg outline-none"
            style={inputStyle}
          />
        </label>

        {error && (
          <p role="alert" className="text-sm" style={{ color: 'var(--color-error, #dc2626)' }}>
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={busy}
          className="px-5 py-2.5 rounded-lg text-sm font-medium cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
          style={{ background: 'var(--color-accent)', color: 'white' }}
        >
          {busy ? 'Anmelden …' : 'Anmelden'}
        </button>
      </form>
    </div>
  );
}
