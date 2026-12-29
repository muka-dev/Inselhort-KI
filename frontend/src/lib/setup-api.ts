import { apiFetch } from './api';
import { t } from '../i18n';

// inselhort: API for the first-run setup wizard (/setup).

export interface WizardHardware {
  cpu: string;
  cores: number;
  ram_gb: number;
  gpu: string | null;
  gpu_vram_gb: number;
  free_disk_gb: number;
  usable_model_gb: number;
  checks: { key: string; ok: boolean; label: string }[];
  status: 'ok' | 'limited';
}

export interface WizardModel {
  id: string;
  family: string;
  origin: string;
  recommended: boolean;
  size_gb: number;
  minutes: number;
  fits: boolean;
  installed: boolean;
  desc: string;
}

// Matches GET /v1/memory/backends (PR 18).
export interface WizardBackend {
  id: string;
  label: string;
  description: string;
  size: string;
  needs_service: boolean;
  installed: boolean;
  selected: boolean;
  status: string;
  options: { key: string; label: string; default: string }[];
}

export interface PullEvent {
  pct?: number;
  done_gb?: number;
  total_gb?: number;
  status?: string;
  error?: string;
}

async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(path);
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

export const fetchSetupState = () => getJson<{ completed: boolean }>('/v1/setup/state');
export const fetchWizardHardware = () => getJson<WizardHardware>('/v1/setup/hardware');
export interface WizardLocalDir {
  dir: string;
  models: { name: string; complete: boolean }[];
  orphan_bytes: number;
}
export type WizardStorage = {
  status: 'ok' | 'fehler' | 'nicht_konfiguriert';
  checks: { key: string; ok: boolean; label: string }[];
  detail?: string;
  fido2_registered?: boolean;
  slot_count?: number;
  has_two_slots?: boolean;
};
/** Read-only LUKS status of the data volume. */
export const fetchWizardStorage = () => getJson<WizardStorage>('/v1/setup/storage');
export const fetchWizardModels = () =>
  getJson<{ options: WizardModel[]; local: WizardLocalDir[] }>('/v1/setup/models');
const SQLITE_ONLY: WizardBackend[] = [
  {
    id: 'sqlite', label: 'Standard (SQLite)', size: 'small', needs_service: false,
    description: t('pages.setup.sqliteDesc'),
    installed: true, selected: true, status: 'ready', options: [],
  },
];

/** Backend list from the memory API; SQLite only while the API is not available. */
export async function fetchWizardBackends(): Promise<WizardBackend[]> {
  try {
    const res = await apiFetch('/v1/memory/backends');
    if (!res.ok) return SQLITE_ONLY;
    return (await res.json()).backends as WizardBackend[];
  } catch {
    return SQLITE_ONLY;
  }
}

/** Saves the choice via PUT /v1/memory/backend. Throws a customer-friendly message. */
export async function selectMemoryBackend(
  backend: string,
  options: Record<string, string> = {},
): Promise<void> {
  if (backend === 'sqlite') return;
  const res = await apiFetch('/v1/memory/backend', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ backend, options }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(typeof err.detail === 'string' ? err.detail : t('common.err.memoryStart'));
  }
}

export async function finishSetup(model: string): Promise<void> {
  const res = await apiFetch('/v1/setup/finish', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model }),
  });
  if (!res.ok) throw new Error(String(res.status));
}

/** Streams model download progress. Resolves when the stream ends. */
export async function pullWizardModel(
  model: string,
  onEvent: (e: PullEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await apiFetch('/v1/setup/pull', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model, confirmed: true }), // Klick auf „Download“ ist die Freigabe
    signal,
  });
  if (!res.ok || !res.body) {
    onEvent({ error: t('common.err.download') });
    return;
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      if (chunk.startsWith('data: ')) {
        try {
          onEvent(JSON.parse(chunk.slice(6)));
        } catch {
          /* ignore malformed chunk */
        }
      }
    }
  }
}
