import { apiFetch } from './api';

// Bildgenerierung: lokal (CPU/Gerät, opt-in) oder GPU auf Abruf (Hetzner, nach Kostenbestätigung).
// Der Token des GPU-Anbieters liegt nur im Server; das Frontend sieht ihn nie.

export type ImageMode = 'local' | 'gpu';
export type ImageErrorKind = 'disabled' | 'unreachable' | 'confirm' | 'busy' | 'timeout' | 'invalid' | 'backend';

export interface GpuQuote {
  server_type: string;
  location: string;
  max_minutes: number;
  max_eur: number;
  billing: string;
}

export class ImageApiError extends Error {
  constructor(public kind: ImageErrorKind, message: string) {
    super(message);
  }
}

export function classifyImageError(status: number, detail: string): ImageErrorKind {
  if (status === 503) return detail.includes('deaktiviert') ? 'disabled' : 'unreachable';
  if (status === 409) return detail.includes('läuft') ? 'busy' : 'confirm';
  if (status === 504) return 'timeout';
  if (status === 400) return 'invalid';
  return 'backend';
}

async function failure(res: Response): Promise<ImageApiError> {
  const body = await res.json().catch(() => ({ detail: res.statusText }));
  const detail = typeof body.detail === 'string' && body.detail ? body.detail : `Fehler ${res.status}`;
  return new ImageApiError(classifyImageError(res.status, detail), detail);
}

export async function getGpuQuote(): Promise<GpuQuote> {
  const res = await apiFetch('/v1/images/gpu/quote');
  if (!res.ok) throw await failure(res);
  return res.json();
}

export async function generateImage(opts: {
  prompt: string;
  size: string;
  mode: ImageMode;
  confirm?: boolean;
}): Promise<string[]> {
  const path = opts.mode === 'gpu' ? '/v1/images/gpu/generations' : '/v1/images/generations';
  const res = await apiFetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt: opts.prompt, size: opts.size, n: 1, confirm: !!opts.confirm }),
  });
  if (!res.ok) throw await failure(res);
  const data = await res.json();
  return (data.data as { b64_json: string }[]).map((d) => `data:image/png;base64,${d.b64_json}`);
}
