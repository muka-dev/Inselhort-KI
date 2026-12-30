import { useState } from 'react';
import { Copy, ShieldCheck, Trash2 } from 'lucide-react';
import { useT, type TKey } from '../i18n';
import {
  anonymizeText,
  deleteAnonymization,
  restoreText,
  type AnonymizeResult,
} from '../lib/anonymize-api';

const fieldStyle = {
  background: 'var(--color-bg-secondary)',
  color: 'var(--color-text)',
  border: '1px solid var(--color-border)',
};

const btnStyle = {
  background: 'var(--color-bg-secondary)',
  color: 'var(--color-text-secondary)',
  border: '1px solid var(--color-border)',
};

export function AnonymizePage() {
  const t = useT();
  const [input, setInput] = useState('');
  const [terms, setTerms] = useState('');
  const [result, setResult] = useState<AnonymizeResult | null>(null);
  const [restoreInput, setRestoreInput] = useState('');
  const [restored, setRestored] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const run = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    setRestored(null);
    try {
      const list = terms.split('\n').map((x) => x.trim()).filter(Boolean);
      const r = await anonymizeText(input, list);
      setResult(r);
      setRestoreInput(r.text);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const restore = async () => {
    if (!result) return;
    setError(null);
    try {
      setRestored(await restoreText(result.id, restoreInput));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const remove = async () => {
    if (!result) return;
    setError(null);
    try {
      await deleteAnonymization(result.id);
      setResult(null);
      setRestored(null);
      setRestoreInput('');
      setNotice(t('pages.anonymize.deleted'));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const copy = () => result && navigator.clipboard.writeText(result.text);

  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div className="max-w-4xl mx-auto w-full flex flex-col gap-6">
        <header>
          <h1 className="text-lg font-semibold flex items-center gap-2" style={{ color: 'var(--color-text)' }}>
            <ShieldCheck size={18} /> {t('pages.anonymize.title')}
          </h1>
          <p className="text-sm mt-1" style={{ color: 'var(--color-text-tertiary)' }}>
            {t('pages.anonymize.intro')}
          </p>
        </header>

        <section className="flex flex-col gap-2">
          <label className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
            {t('pages.anonymize.inputLabel')}
          </label>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={t('pages.anonymize.inputPlaceholder')}
            rows={8}
            className="rounded-lg p-3 text-sm font-mono"
            style={fieldStyle}
          />
          <label className="text-sm font-medium mt-2" style={{ color: 'var(--color-text)' }}>
            {t('pages.anonymize.termsLabel')}
          </label>
          <textarea
            value={terms}
            onChange={(e) => setTerms(e.target.value)}
            rows={3}
            className="rounded-lg p-3 text-sm"
            style={fieldStyle}
          />
          <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
            {t('pages.anonymize.termsHint')}
          </p>
          <div>
            <button
              onClick={run}
              disabled={busy || !input.trim()}
              className="px-4 py-2 rounded-lg text-sm font-medium cursor-pointer disabled:opacity-50"
              style={btnStyle}
            >
              {busy ? t('pages.anonymize.running') : t('pages.anonymize.run')}
            </button>
          </div>
        </section>

        {error && (
          <p role="alert" className="text-sm" style={{ color: 'var(--color-error, #c0392b)' }}>
            {error}
          </p>
        )}
        {notice && <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>{notice}</p>}

        {result && (
          <section className="flex flex-col gap-3">
            <div
              role="note"
              className="rounded-lg p-3 text-sm"
              style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
            >
              {t('pages.anonymize.reviewNotice')}
            </div>
            <ul className="text-sm flex flex-wrap gap-x-4 gap-y-1" style={{ color: 'var(--color-text-secondary)' }}>
              {Object.keys(result.counts).length === 0 && <li>{t('pages.anonymize.none')}</li>}
              {Object.entries(result.counts).map(([kind, n]) => (
                <li key={kind}>
                  {t(`pages.anonymize.kind.${kind}` as TKey)}: {n}
                </li>
              ))}
            </ul>
            <label className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
              {t('pages.anonymize.outputLabel')}
            </label>
            <textarea readOnly value={result.text} rows={8} className="rounded-lg p-3 text-sm font-mono" style={fieldStyle} />
            <div className="flex flex-wrap items-center gap-2">
              <button onClick={copy} className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer" style={btnStyle}>
                <Copy size={12} /> {t('pages.anonymize.copy')}
              </button>
              <span className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                {t('pages.anonymize.jobId')}: <code>{result.id}</code>
              </span>
              <button onClick={remove} className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer" style={btnStyle}>
                <Trash2 size={12} /> {t('pages.anonymize.delete')}
              </button>
            </div>

            <label className="text-sm font-medium mt-2" style={{ color: 'var(--color-text)' }}>
              {t('pages.anonymize.restoreLabel')}
            </label>
            <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>{t('pages.anonymize.restoreHint')}</p>
            <textarea value={restoreInput} onChange={(e) => setRestoreInput(e.target.value)} rows={4} className="rounded-lg p-3 text-sm font-mono" style={fieldStyle} />
            <div>
              <button onClick={restore} className="px-4 py-2 rounded-lg text-sm font-medium cursor-pointer" style={btnStyle}>
                {t('pages.anonymize.restoreRun')}
              </button>
            </div>
            {restored !== null && (
              <>
                <label className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                  {t('pages.anonymize.restoreOutput')}
                </label>
                <textarea readOnly value={restored} rows={4} className="rounded-lg p-3 text-sm font-mono" style={fieldStyle} />
              </>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
