import { apiFetch } from './api';

// Anonymisierung läuft lokal im Backend (/v1/anonymize). Jeder Aufruf geht über
// apiFetch(), damit der Bearer-Header bei aktiver Anmeldung mitgeschickt wird.

export interface AnonymizeResult {
  id: string;
  text: string;
  counts: Record<string, number>;
  review_required: boolean;
}

async function errorDetail(res: Response, fallback: string): Promise<string> {
  const err = await res.json().catch(() => ({ detail: res.statusText }));
  return typeof err.detail === 'string' && err.detail ? err.detail : fallback;
}

export async function anonymizeText(text: string, terms: string[]): Promise<AnonymizeResult> {
  const res = await apiFetch('/v1/anonymize', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, terms }),
  });
  if (!res.ok) throw new Error(await errorDetail(res, `Anonymisierung fehlgeschlagen (${res.status})`));
  return res.json();
}

export async function restoreText(id: string, text: string): Promise<string> {
  const res = await apiFetch(`/v1/anonymize/${encodeURIComponent(id)}/restore`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error(await errorDetail(res, `Rückübersetzung fehlgeschlagen (${res.status})`));
  const data = await res.json();
  return data.text as string;
}

export async function deleteAnonymization(id: string): Promise<void> {
  const res = await apiFetch(`/v1/anonymize/${encodeURIComponent(id)}`, { method: 'DELETE' });
  if (!res.ok) throw new Error(await errorDetail(res, `Löschen fehlgeschlagen (${res.status})`));
}
