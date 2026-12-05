import { useEffect, useRef, useState } from 'react';
import { Loader2, Check } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { BRAND_NAME } from '../lib/brand';

// Wie lange der Start dauern darf, bevor wir einen Fehler zeigen (Backend + Modell brauchen ~2 Min.).
export const STARTUP_TIMEOUT_MS = 4 * 60 * 1000;

// Vor dem ersten Kontakt gibt es nur Wartezustände; wir behaupten nichts, was wir nicht prüfen.
function waitingLabel(elapsedMs: number): string {
  if (elapsedMs < 15_000) return `Booting up ${BRAND_NAME} …`;
  if (elapsedMs < 60_000) return 'Starting local services …';
  return 'Waiting for backend services — this can take a couple of minutes …';
}

async function probe(path: string, test?: (body: any) => boolean): Promise<boolean> {
  try {
    const res = await apiFetch(path);
    if (!res.ok) return false;
    if (!test) return true;
    return test(await res.json());
  } catch {
    return false;
  }
}

// Echte Prüfungen nach dem ersten Kontakt, jeweils mit ehrlichem Ergebnis.
const CHECKS: { label: string; path: string; test?: (b: any) => boolean; miss: string }[] = [
  { label: 'Loading configuration', path: '/v1/info', miss: 'Configuration not available yet' },
  {
    label: 'Checking language model',
    path: '/v1/models',
    test: (b) => Array.isArray(b?.data) && b.data.length > 0,
    miss: 'No model loaded yet',
  },
  { label: 'Checking data sources', path: '/v1/connectors', miss: 'Data sources not available yet' },
];

type Phase = 'idle' | 'waiting' | 'checking' | 'error';

/** Statusleiste für den Start. Zeigt Fehler erst nach STARTUP_TIMEOUT_MS oder wenn ein laufendes Backend ausfällt. */
export function StartupStatus({ apiReachable, onChangeUrl }: { apiReachable: boolean | null; onChangeUrl: () => void }) {
  const [phase, setPhase] = useState<Phase>('idle');
  const [text, setText] = useState('');
  const [done, setDone] = useState<string[]>([]);
  const startedAt = useRef(Date.now());
  const wasUp = useRef(false);

  // Wartephase: Text wechselt mit der verstrichenen Zeit, nach Timeout Fehler.
  useEffect(() => {
    if (apiReachable !== false) return;
    if (wasUp.current) { setPhase('error'); return; } // laufendes Backend weg: sofort melden
    const tick = () => {
      const elapsed = Date.now() - startedAt.current;
      if (elapsed >= STARTUP_TIMEOUT_MS) { setPhase('error'); return; }
      setPhase('waiting');
      setText(waitingLabel(elapsed));
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [apiReachable]);

  // Backend erreichbar: nur wenn vorher Wartephase lief, kurz die echten Prüfungen zeigen.
  useEffect(() => {
    if (apiReachable !== true) return;
    const hadStartup = phase === 'waiting' || phase === 'error';
    wasUp.current = true;
    if (!hadStartup) { setPhase('idle'); return; }
    let cancelled = false;
    (async () => {
      setPhase('checking');
      setDone(['Backend connected']);
      for (const c of CHECKS) {
        if (cancelled) return;
        setText(`${c.label} …`);
        const ok = await probe(c.path, c.test);
        if (cancelled) return;
        setDone((d) => [...d, ok ? c.label.replace(/^(Loading|Checking)/, (m) => (m === 'Loading' ? 'Loaded' : 'Checked')) : c.miss]);
      }
      setText('Ready');
      setTimeout(() => !cancelled && setPhase('idle'), 1500);
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiReachable]);

  if (phase === 'idle') return null;

  if (phase === 'error') {
    return (
      <div
        className="flex items-center gap-3 px-4 py-2 text-sm shrink-0"
        style={{
          background: 'color-mix(in srgb, var(--color-error) 8%, transparent)',
          borderBottom: '1px solid color-mix(in srgb, var(--color-error) 15%, transparent)',
          color: 'var(--color-text)',
        }}
      >
        <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: 'var(--color-error)' }} />
        <span>{BRAND_NAME} backend not reachable</span>
        <button onClick={onChangeUrl} className="text-sm underline cursor-pointer ml-auto shrink-0" style={{ color: 'var(--color-accent)' }}>
          Change URL
        </button>
      </div>
    );
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-3 px-4 py-2 text-sm shrink-0"
      style={{
        background: 'var(--color-accent-subtle)',
        borderBottom: '1px solid var(--color-border)',
        color: 'var(--color-text)',
      }}
    >
      {phase === 'checking' && text === 'Ready' ? (
        <Check size={14} style={{ color: 'var(--color-accent)' }} />
      ) : (
        <Loader2 size={14} className="animate-spin shrink-0" style={{ color: 'var(--color-accent)' }} />
      )}
      <span>{text}</span>
      {phase === 'checking' && (
        <span className="ml-auto text-xs truncate" style={{ color: 'var(--color-text-tertiary)' }}>
          {done.join(' · ')}
        </span>
      )}
    </div>
  );
}
