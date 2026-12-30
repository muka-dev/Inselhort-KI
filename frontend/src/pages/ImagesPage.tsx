import { useEffect, useState } from 'react';
import { Download, ImageIcon } from 'lucide-react';
import { useT, type TKey } from '../i18n';
import { generateImage, getGpuQuote, ImageApiError, type GpuQuote, type ImageMode } from '../lib/image-api';

const fieldStyle = {
  background: 'var(--color-bg-secondary)',
  color: 'var(--color-text)',
  border: '1px solid var(--color-border)',
};

const SIZES = ['512x512', '768x768', '1024x1024'];

export function ImagesPage() {
  const t = useT();
  const [prompt, setPrompt] = useState('');
  const [size, setSize] = useState(SIZES[0]);
  const [mode, setMode] = useState<ImageMode>('local');
  const [confirm, setConfirm] = useState(false);
  const [quote, setQuote] = useState<GpuQuote | null>(null);
  const [images, setImages] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ImageApiError | null>(null);

  useEffect(() => {
    if (mode !== 'gpu') return;
    getGpuQuote().then(setQuote).catch((e) => setError(e instanceof ImageApiError ? e : null));
  }, [mode]);

  const needsConfirm = mode === 'gpu';
  const canGenerate = prompt.trim().length > 0 && !busy && (!needsConfirm || confirm);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setImages(await generateImage({ prompt, size, mode, confirm }));
    } catch (e) {
      setError(e instanceof ImageApiError ? e : new ImageApiError('backend', String(e)));
    } finally {
      setBusy(false);
    }
  };

  const errorKey = (kind: ImageApiError['kind']): TKey => `pages.images.error.${kind}` as TKey;

  return (
    <div className="max-w-3xl mx-auto p-6 space-y-5">
      <header className="space-y-1">
        <h1 className="text-xl font-semibold flex items-center gap-2" style={{ color: 'var(--color-text)' }}>
          <ImageIcon size={20} /> {t('pages.images.title' as TKey)}
        </h1>
        <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>{t('pages.images.intro' as TKey)}</p>
      </header>

      <label className="block space-y-1">
        <span className="text-sm">{t('pages.images.promptLabel' as TKey)}</span>
        <textarea
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          rows={3}
          maxLength={2000}
          placeholder={t('pages.images.promptPlaceholder' as TKey)}
          className="w-full rounded-lg p-3 text-sm"
          style={fieldStyle}
        />
      </label>

      <div className="flex flex-wrap gap-4 items-end">
        <label className="space-y-1">
          <span className="text-sm">{t('pages.images.sizeLabel' as TKey)}</span>
          <select value={size} onChange={(e) => setSize(e.target.value)} className="block rounded-lg p-2 text-sm" style={fieldStyle}>
            {SIZES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <label className="space-y-1">
          <span className="text-sm">{t('pages.images.modeLabel' as TKey)}</span>
          <select value={mode} onChange={(e) => { setMode(e.target.value as ImageMode); setConfirm(false); }} className="block rounded-lg p-2 text-sm" style={fieldStyle}>
            <option value="local">{t('pages.images.modeLocal' as TKey)}</option>
            <option value="gpu">{t('pages.images.modeGpu' as TKey)}</option>
          </select>
        </label>
      </div>

      {needsConfirm && quote && (
        <div className="rounded-lg p-3 text-sm space-y-2" style={fieldStyle}>
          <p>{t('pages.images.gpuNotice' as TKey)}</p>
          <p>
            {quote.server_type} · {quote.location} · max. {quote.max_eur.toFixed(2)} € · {quote.max_minutes} min
          </p>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
            {t('pages.images.gpuConfirm' as TKey)}
          </label>
        </div>
      )}

      <button
        type="button"
        disabled={!canGenerate}
        onClick={run}
        className="rounded-lg px-4 py-2 text-sm font-medium disabled:opacity-50"
        style={{ background: 'var(--color-accent, #1d4ed8)', color: '#fff' }}
      >
        {busy ? t('pages.images.generating' as TKey) : t('pages.images.generate' as TKey)}
      </button>

      {error && (
        <p role="alert" className="text-sm rounded-lg p-3" style={{ ...fieldStyle, color: 'var(--color-error, #b91c1c)' }}>
          {t(errorKey(error.kind))}
        </p>
      )}

      <section className="space-y-2">
        <h2 className="text-sm font-medium">{t('pages.images.resultTitle' as TKey)}</h2>
        {images.length === 0 ? (
          <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>{t('pages.images.empty' as TKey)}</p>
        ) : (
          images.map((src, i) => (
            <div key={i} className="space-y-2">
              <img src={src} alt={prompt} className="rounded-lg max-w-full" />
              <a href={src} download={`inselhort-bild-${i + 1}.png`} className="inline-flex items-center gap-1 text-sm underline">
                <Download size={14} /> {t('pages.images.download' as TKey)}
              </a>
            </div>
          ))
        )}
      </section>
    </div>
  );
}
