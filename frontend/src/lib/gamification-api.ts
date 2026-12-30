import { apiFetch } from './api';

// Hortstand: Fortschritt aus echten Prüfungen auf dieser Box (/v1/gamification).
// Keine Daten verlassen das Gerät. Punkte entstehen nur aus belegten Läufen.

export interface GamificationMission {
  id: 'passkey' | 'schluessel' | 'restore' | 'notfall';
  title: string;
  hint: string;
  passed: boolean;
  last_run: string | null;
}

export interface GamificationBadge {
  id: string;
  title: string;
  earned: boolean;
}

export interface GamificationStatus {
  enabled: boolean;
  pegel: number;
  missions: GamificationMission[];
  insel: { id: string; built: boolean }[];
  badges: GamificationBadge[];
  note: string;
}

async function errorDetail(res: Response, fallback: string): Promise<string> {
  const err = await res.json().catch(() => ({ detail: res.statusText }));
  return typeof err.detail === 'string' && err.detail ? err.detail : fallback;
}

export async function fetchGamification(): Promise<GamificationStatus> {
  const res = await apiFetch('/v1/gamification');
  if (!res.ok) throw new Error(await errorDetail(res, `Hortstand (${res.status})`));
  return res.json();
}

export async function setGamificationEnabled(enabled: boolean): Promise<GamificationStatus> {
  const res = await apiFetch('/v1/gamification/settings', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
  if (!res.ok) throw new Error(await errorDetail(res, `Hortstand (${res.status})`));
  return res.json();
}

export async function runGamificationCheck(
  kind: 'restore' | 'notfall',
): Promise<GamificationStatus> {
  const path = kind === 'restore' ? '/v1/gamification/probes/restore' : '/v1/gamification/drills/notfall';
  const res = await apiFetch(path, { method: 'POST' });
  if (!res.ok) throw new Error(await errorDetail(res, `Prüfung (${res.status})`));
  return res.json();
}
