import { apiFetch } from './api';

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

export interface WizardBackend {
  id: string;
  title: string;
  tech: string;
  desc: string;
  status: 'available' | 'soon';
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
export const fetchWizardModels = () =>
  getJson<{ options: WizardModel[] }>('/v1/setup/models').then((r) => r.options);
export const fetchWizardBackends = () =>
  getJson<{ backends: WizardBackend[] }>('/v1/setup/memory-backends').then((r) => r.backends);

export async function finishSetup(model: string, memoryBackend: string): Promise<void> {
  const res = await apiFetch('/v1/setup/finish', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model, memory_backend: memoryBackend }),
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
    body: JSON.stringify({ model }),
    signal,
  });
  if (!res.ok || !res.body) {
    onEvent({ error: 'The download could not be started. Please try again.' });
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
