import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import {
  CheckCircle2, AlertTriangle, Cpu, MemoryStick, HardDrive, Zap, Loader2,
  Database, ShieldCheck, ArrowRight, ArrowLeft, Download,
} from 'lucide-react';
import { BrandLogo } from '../components/BrandLogo';
import { SourcePicker } from '../components/setup/SourcePicker';
import { SourceConnectFlow } from '../components/setup/SourceConnectFlow';
import {
  fetchWizardHardware, fetchWizardModels, fetchWizardBackends, finishSetup, type WizardLocalDir,
  fetchWizardStorage, type WizardStorage,
  pullWizardModel, selectMemoryBackend,
  type WizardHardware, type WizardModel, type WizardBackend, type PullEvent,
} from '../lib/setup-api';
import { useT } from '../i18n';

const card = {
  background: 'var(--color-surface)',
  border: '1px solid var(--color-border)',
} as const;

function Primary({ children, onClick, disabled }: {
  children: React.ReactNode; onClick: () => void; disabled?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-medium cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
      style={{ background: 'var(--color-accent)', color: 'white' }}
    >
      {children}
    </button>
  );
}

function Ghost({ children, onClick }: { children: React.ReactNode; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-sm cursor-pointer"
      style={{ color: 'var(--color-text-secondary)' }}
    >
      {children}
    </button>
  );
}

function Stat({ icon: Icon, label, value, ok }: {
  icon: typeof Cpu; label: string; value: string; ok?: boolean;
}) {
  return (
    <div className="flex items-center gap-3 p-4 rounded-xl" style={card}>
      <div
        className="w-10 h-10 rounded-lg flex items-center justify-center shrink-0"
        style={{ background: 'var(--color-accent-subtle)', color: 'var(--color-accent)' }}
      >
        <Icon size={18} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>{label}</div>
        <div className="text-sm font-medium truncate" style={{ color: 'var(--color-text)' }}>{value}</div>
      </div>
      {ok !== undefined && (ok
        ? <CheckCircle2 size={18} style={{ color: '#16a34a' }} />
        : <AlertTriangle size={18} style={{ color: '#d97706' }} />)}
    </div>
  );
}

function ModelStep({ models, selected, onSelect, hardware }: {
  models: WizardModel[]; selected: string; onSelect: (id: string) => void;
  hardware: WizardHardware | null;
}) {
  const t = useT();
  return (
    <div className="flex flex-col gap-3">
      {models.map((m) => (
        <button
          key={m.id}
          onClick={() => onSelect(m.id)}
          className="text-left p-4 rounded-xl cursor-pointer transition-all"
          style={{
            ...card,
            borderColor: selected === m.id ? 'var(--color-accent)' : 'var(--color-border)',
            boxShadow: selected === m.id ? '0 0 0 3px var(--color-accent-subtle)' : 'none',
          }}
        >
          <div className="flex items-center gap-2 mb-1">
            <span className="font-semibold text-sm" style={{ color: 'var(--color-text)' }}>{m.family}</span>
            {m.recommended && (
              <span className="text-[11px] px-2 py-0.5 rounded-full"
                style={{ background: 'var(--color-accent-subtle)', color: 'var(--color-accent)' }}>
                {t('pages.setup.model.recommended')}
              </span>
            )}
            {m.installed && (
              <span className="text-[11px] px-2 py-0.5 rounded-full"
                style={{ background: 'rgba(22,163,74,0.1)', color: '#16a34a' }}>
                {t('pages.setup.model.installed')}
              </span>
            )}
          </div>
          <div className="text-sm mb-2" style={{ color: 'var(--color-text-secondary)' }}>{m.desc}</div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
            <span>{m.origin}</span>
            <span>{m.installed ? t('pages.setup.model.noDownload') : t('pages.setup.model.download', { size: m.size_gb, minutes: m.minutes })}</span>
            {!m.fits && <span style={{ color: '#d97706' }}>{t('pages.setup.model.slow')}</span>}
          </div>
        </button>
      ))}
      {hardware && hardware.free_disk_gb < 10 && (
        <div className="text-xs" style={{ color: '#d97706' }}>
          {t('pages.setup.model.lowDisk', { free: hardware.free_disk_gb })}
        </div>
      )}
    </div>
  );
}

export function SetupPage() {
  const t = useT();
  const steps = [
    t('pages.setup.step.welcome'), t('pages.setup.step.check'), t('pages.setup.step.model'),
    t('pages.setup.step.memory'), t('pages.setup.step.sources'), t('pages.setup.step.done'),
  ];
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [storage, setStorage] = useState<WizardStorage | null>(null);
  const [hw, setHw] = useState<WizardHardware | null>(null);
  const [models, setModels] = useState<WizardModel[]>([]);
  const [localDirs, setLocalDirs] = useState<WizardLocalDir[]>([]);
  const [backends, setBackends] = useState<WizardBackend[]>([]);
  const [model, setModel] = useState('');
  const [backend, setBackend] = useState('sqlite');
  const [dsn, setDsn] = useState('');
  const [memError, setMemError] = useState('');
  const [memBusy, setMemBusy] = useState(false);
  const [pull, setPull] = useState<PullEvent | null>(null);
  const [pulling, setPulling] = useState(false);
  const [modelReady, setModelReady] = useState(false);
  const [srcIds, setSrcIds] = useState<string[] | null>(null);
  const [saving, setSaving] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    fetchWizardHardware().then(setHw).catch(() => setHw(null));
    fetchWizardStorage().then(setStorage).catch(() => setStorage(null));
    fetchWizardBackends().then((b) => {
      setBackends(b);
      setBackend(b.find((x) => x.selected)?.id ?? 'sqlite');
    });
    fetchWizardModels().then(({ options, local }) => {
      setModels(options);
      setLocalDirs(local);
      // Vorhandenes Modell zuerst: dann entfällt der Download.
      const pick = options.find((x) => x.recommended && x.installed)
        ?? options.find((x) => x.installed)
        ?? options.find((x) => x.recommended) ?? options[0];
      if (pick) setModel(pick.id);
    }).catch(() => {});
    return () => abortRef.current?.abort();
  }, []);

  const chosen = models.find((m) => m.id === model);

  const startPull = async () => {
    if (!chosen) return;
    if (chosen.installed) { setModelReady(true); setStep(3); return; }
    setPulling(true);
    setPull({ pct: 0, status: 'prepare' });
    const ac = new AbortController();
    abortRef.current = ac;
    let failed = false;
    try {
      await pullWizardModel(chosen.id, (e) => {
        setPull(e);
        if (e.error) failed = true;
      }, ac.signal);
    } catch {
      if (!ac.signal.aborted) {
        failed = true;
        setPull({ error: t('pages.setup.pull.interrupted') });
      }
    }
    setPulling(false);
    if (!failed && !ac.signal.aborted) { setModelReady(true); setStep(3); }
  };

  const finish = async () => {
    setSaving(true);
    try { await finishSetup(model); } catch { /* non-fatal: defaults stay */ }
    setSaving(false);
    nav('/', { replace: true });
  };

  const confirmMemory = async () => {
    setMemBusy(true);
    setMemError('');
    try {
      await selectMemoryBackend(backend, backend === 'pgvector' && dsn ? { dsn } : {});
      setStep(4);
    } catch (e) {
      setMemError(e instanceof Error ? e.message : t('pages.setup.memory.startFailed'));
    }
    setMemBusy(false);
  };

  const pct = pull?.pct ?? 0;

  return (
    <div className="fixed inset-0 overflow-auto flex items-center justify-center" style={{ background: 'var(--color-bg)' }}>
      <div className="w-full max-w-2xl mx-6 my-8 p-8 rounded-2xl"
        style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}>
        {/* progress */}
        <div className="flex items-center gap-1.5 mb-8" aria-label={t('pages.setup.progress')}>
          {steps.map((s, i) => (
            <div key={s} className="flex-1">
              <div className="h-1.5 rounded-full transition-all"
                style={{ background: i <= step ? 'var(--color-accent)' : 'var(--color-bg-tertiary)' }} />
              <div className="text-[11px] mt-1.5"
                style={{ color: i === step ? 'var(--color-text)' : 'var(--color-text-tertiary)' }}>{s}</div>
            </div>
          ))}
        </div>

        {step === 0 && (
          <div className="text-center py-4">
            <div className="flex justify-center mb-6"><BrandLogo height={56} /></div>
            <h1 className="text-2xl font-semibold mb-3" style={{ color: 'var(--color-text)' }}>{t('pages.setup.welcome.title')}</h1>
            <p className="text-sm mb-2" style={{ color: 'var(--color-text-secondary)' }}>
              {t('pages.setup.welcome.intro')}
            </p>
            <p className="text-sm mb-8 inline-flex items-center gap-2" style={{ color: 'var(--color-text-secondary)' }}>
              <ShieldCheck size={16} style={{ color: 'var(--color-accent)' }} />
              {t('pages.setup.welcome.privacy')}
            </p>
            <div><Primary onClick={() => setStep(1)}>{t('pages.setup.welcome.start')} <ArrowRight size={16} /></Primary></div>
          </div>
        )}

        {step === 1 && (
          <div>
            <h2 className="text-xl font-semibold mb-1" style={{ color: 'var(--color-text)' }}>{t('pages.setup.check.title')}</h2>
            <p className="text-sm mb-5" style={{ color: 'var(--color-text-secondary)' }}>
              {t('pages.setup.check.intro')}
            </p>
            {!hw ? (
              <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                <Loader2 size={16} className="animate-spin" /> {t('pages.setup.check.looking')}
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <Stat icon={Cpu} label={t('pages.setup.check.processor')} value={t('pages.setup.check.cores', { cpu: hw.cpu, cores: hw.cores })} />
                <Stat icon={MemoryStick} label={t('pages.setup.check.memory')} value={`${hw.ram_gb} GB`}
                  ok={hw.checks.find((c) => c.key === 'ram')?.ok} />
                <Stat icon={Zap} label={t('pages.setup.check.graphics')} value={hw.gpu ?? t('pages.setup.check.cpuOnly')} />
                <Stat icon={HardDrive} label={t('pages.setup.check.storage')} value={`${hw.free_disk_gb} GB`}
                  ok={hw.checks.find((c) => c.key === 'disk')?.ok} />
              </div>
            )}
            {storage && storage.status !== 'nicht_konfiguriert' && (
              <div className="mt-4 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                <div className="font-medium mb-1" style={{ color: storage.status === 'ok' ? 'var(--color-text)' : '#d97706' }}>
                  {storage.status === 'ok' ? 'Verschlüsselter Speicher: geprüft' : 'Verschlüsselter Speicher: nicht geprüft'}
                </div>
                <ul className="text-xs space-y-0.5">
                  {storage.checks.map((c) => (
                    <li key={c.key}>{c.ok ? 'ok' : 'fehlt'}: {c.label}</li>
                  ))}
                  {storage.slot_count !== undefined && (
                    <li>Schlüssel-Steckplätze belegt: {storage.slot_count}</li>
                  )}
                </ul>
              </div>
            )}
            {hw?.status === 'limited' && (
              <p className="text-xs mt-4" style={{ color: '#d97706' }}>
                {t('pages.setup.check.limited')}
              </p>
            )}
            <div className="flex justify-between mt-8">
              <Ghost onClick={() => setStep(0)}><ArrowLeft size={16} /> {t('common.back')}</Ghost>
              <Primary onClick={() => setStep(2)} disabled={!hw}>{t('pages.setup.continue')} <ArrowRight size={16} /></Primary>
            </div>
          </div>
        )}

        {step === 2 && (
          <div>
            <h2 className="text-xl font-semibold mb-1" style={{ color: 'var(--color-text)' }}>{t('pages.setup.model.title')}</h2>
            <p className="text-sm mb-5" style={{ color: 'var(--color-text-secondary)' }}>
              {t('pages.setup.model.intro')}
            </p>
            {localDirs.length > 0 && (
              <div className="text-xs mb-4 flex flex-col gap-1" style={{ color: 'var(--color-text-secondary)' }}>
                <span className="font-semibold" style={{ color: 'var(--color-text)' }}>Found on this box:</span>
                {localDirs.map((d) => (
                  <div key={d.dir}>
                    <span className="font-mono">{d.dir}</span>
                    {d.models.length === 0 ? ' · no models' : ` · ${d.models.map((m) => `${m.name}${m.complete ? '' : ' (incomplete)'}`).join(', ')}`}
                    {d.orphan_bytes > 0 ? ` · ${Math.round(d.orphan_bytes / 1e6)} MB unused leftovers` : ''}
                  </div>
                ))}
              </div>
            )}
            {models.length === 0 ? (
              <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                <Loader2 size={16} className="animate-spin" /> {t('pages.setup.model.loading')}
              </div>
            ) : pulling || pull ? (
              <div className="p-5 rounded-xl" style={card}>
                <div className="flex items-center gap-2 mb-3 text-sm font-medium" style={{ color: 'var(--color-text)' }}>
                  <Download size={16} style={{ color: 'var(--color-accent)' }} />
                  {pull?.error ? t('pages.setup.model.paused') : t('pages.setup.model.downloading', { name: chosen?.family ?? t('pages.setup.model.fallbackName') })}
                </div>
                <div className="h-2.5 rounded-full overflow-hidden" style={{ background: 'var(--color-bg-tertiary)' }}>
                  <div className="h-full rounded-full transition-all"
                    style={{ width: `${pct}%`, background: pull?.error ? '#d97706' : 'var(--color-accent)' }} />
                </div>
                <div className="text-xs mt-2" style={{ color: pull?.error ? '#d97706' : 'var(--color-text-tertiary)' }}>
                  {pull?.error
                    ? pull.error
                    : pull?.total_gb
                      ? t('pages.setup.model.progress', { done: pull.done_gb ?? 0, total: pull.total_gb, pct })
                      : t('pages.setup.model.preparing')}
                </div>
              </div>
            ) : (
              <ModelStep models={models} selected={model} onSelect={setModel} hardware={hw} />
            )}
            <div className="flex justify-between mt-8">
              <Ghost onClick={() => { abortRef.current?.abort(); setPull(null); setPulling(false); setStep(1); }}>
                <ArrowLeft size={16} /> {t('common.back')}
              </Ghost>
              {pull?.error ? (
                <div className="flex gap-2">
                  <Ghost onClick={() => setPull(null)}>{t('pages.setup.model.change')}</Ghost>
                  <Primary onClick={startPull}>{t('common.retry')}</Primary>
                </div>
              ) : (
                <Primary onClick={startPull} disabled={!chosen || pulling}>
                  {chosen?.installed ? t('pages.setup.continue') : t('pages.setup.model.downloadContinue')} <ArrowRight size={16} />
                </Primary>
              )}
            </div>
          </div>
        )}

        {step === 3 && (
          <div>
            <h2 className="text-xl font-semibold mb-1" style={{ color: 'var(--color-text)' }}>{t('pages.setup.memory.title')}</h2>
            <p className="text-sm mb-5" style={{ color: 'var(--color-text-secondary)' }}>
              {t('pages.setup.memory.intro')}
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {backends.map((b) => {
                const off = !b.installed;
                return (
                  <button
                    key={b.id}
                    disabled={off}
                    onClick={() => { setBackend(b.id); setMemError(''); }}
                    className="text-left p-4 rounded-xl transition-all disabled:cursor-not-allowed"
                    style={{
                      ...card,
                      opacity: off ? 0.55 : 1,
                      cursor: off ? 'not-allowed' : 'pointer',
                      borderColor: backend === b.id ? 'var(--color-accent)' : 'var(--color-border)',
                      boxShadow: backend === b.id ? '0 0 0 3px var(--color-accent-subtle)' : 'none',
                    }}
                  >
                    <div className="flex items-center gap-2 mb-1">
                      <Database size={16} style={{ color: 'var(--color-accent)' }} />
                      <span className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>{b.label}</span>
                      {b.id === 'sqlite' && (
                        <span className="text-[11px] px-2 py-0.5 rounded-full"
                          style={{ background: 'var(--color-accent-subtle)', color: 'var(--color-accent)' }}>{t('pages.setup.model.recommended')}</span>
                      )}
                      {off && <span className="text-[11px]" style={{ color: 'var(--color-text-tertiary)' }}>{t('pages.setup.memory.notInstalled')}</span>}
                    </div>
                    <div className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>{b.description}</div>
                  </button>
                );
              })}
            </div>
            {backend === 'pgvector' && (
              <input
                value={dsn}
                onChange={(e) => setDsn(e.target.value)}
                placeholder="postgresql://localhost/inselhort"
                className="mt-4 w-full px-3 py-2 rounded-lg text-sm"
                style={{ ...card, color: 'var(--color-text)' }}
              />
            )}
            {memError && <p className="text-xs mt-3" style={{ color: '#d97706' }}>{memError}</p>}
            <div className="flex justify-between mt-8">
              <Ghost onClick={() => setStep(2)}><ArrowLeft size={16} /> {t('common.back')}</Ghost>
              <Primary onClick={confirmMemory} disabled={memBusy}>{t('pages.setup.continue')} <ArrowRight size={16} /></Primary>
            </div>
          </div>
        )}

        {step === 4 && (
          <div>
            <h2 className="text-xl font-semibold mb-1" style={{ color: 'var(--color-text)' }}>{t('pages.setup.sources.title')}</h2>
            <p className="text-sm mb-5" style={{ color: 'var(--color-text-secondary)' }}>
              {t('pages.setup.sources.intro')}
            </p>
            {srcIds === null ? (
              <>
                <SourcePicker onContinue={(ids) => (ids.length ? setSrcIds(ids) : setStep(5))} />
                <div className="flex justify-between mt-4">
                  <Ghost onClick={() => setStep(3)}><ArrowLeft size={16} /> {t('common.back')}</Ghost>
                  <Ghost onClick={() => setStep(5)}>{t('pages.setup.sources.skip')}</Ghost>
                </div>
              </>
            ) : (
              <SourceConnectFlow selectedIds={srcIds} onComplete={() => setStep(5)} />
            )}
          </div>
        )}

        {step === 5 && (
          <div className="text-center py-4">
            <div className="w-14 h-14 rounded-full flex items-center justify-center mx-auto mb-5"
              style={{ background: 'rgba(22,163,74,0.12)', color: '#16a34a' }}>
              <CheckCircle2 size={30} />
            </div>
            <h2 className="text-2xl font-semibold mb-3" style={{ color: 'var(--color-text)' }}>{t('pages.setup.done.title')}</h2>
            <div className="text-sm mb-8 flex flex-col gap-1" style={{ color: 'var(--color-text-secondary)' }}>
              <span>{t('pages.setup.done.model', { name: chosen?.family ?? t('pages.setup.done.modelDefault') })}{modelReady ? '' : t('pages.setup.done.modelLater')}</span>
              <span>{t('pages.setup.done.memory', { name: backends.find((b) => b.id === backend)?.label ?? t('pages.setup.done.memoryDefault') })}</span>
              <span>{t('pages.setup.done.address', { url: window.location.origin })}</span>
            </div>
            <Primary onClick={finish} disabled={saving}>
              {saving ? <Loader2 size={16} className="animate-spin" /> : null} {t('pages.setup.done.open')} <ArrowRight size={16} />
            </Primary>
          </div>
        )}
      </div>
    </div>
  );
}
