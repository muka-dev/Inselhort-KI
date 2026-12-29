// inselhort: Passkey-Anmeldung (WebAuthn) gegen /v1/auth/*.
// Der Server prüft alles (python-webauthn). Hier nur Kodierung und Browser-Aufruf.
// Ein Sitzungs-Token landet im localStorage und wird wie der API-Schlüssel gesendet.

import { apiFetch } from './api';

export const SESSION_KEY = 'inselhort-session';

export interface AuthStatus {
  passkeys_enabled: boolean;
  passkey_count: number;
  api_key_set: boolean;
  login_required: boolean;
  authenticated: boolean;
}

export interface PasskeyInfo {
  id: string;
  label: string;
  created: string;
}

const b64urlToBuf = (value: string): ArrayBuffer => {
  const b64 = value.replace(/-/g, '+').replace(/_/g, '/');
  const bin = atob(b64 + '='.repeat((4 - (b64.length % 4)) % 4));
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
};

const bufToB64url = (buf: ArrayBuffer): string => {
  let bin = '';
  new Uint8Array(buf).forEach((b) => { bin += String.fromCharCode(b); });
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
};

// Server-Optionen enthalten base64url-Strings, der Browser braucht ArrayBuffer.
const decodeDescriptors = (list?: { id: string; type: string; transports?: string[] }[]) =>
  list?.map((c) => ({ ...c, id: b64urlToBuf(c.id) }));

const decodeCreation = (opts: any): CredentialCreationOptions => ({
  publicKey: {
    ...opts,
    challenge: b64urlToBuf(opts.challenge),
    user: { ...opts.user, id: b64urlToBuf(opts.user.id) },
    excludeCredentials: decodeDescriptors(opts.excludeCredentials),
  },
});

const decodeRequest = (opts: any): CredentialRequestOptions => ({
  publicKey: {
    ...opts,
    challenge: b64urlToBuf(opts.challenge),
    allowCredentials: decodeDescriptors(opts.allowCredentials),
  },
});

const encodeCredential = (cred: PublicKeyCredential) => {
  const r = cred.response as any;
  const response: Record<string, string> = {};
  for (const key of ['clientDataJSON', 'attestationObject', 'authenticatorData', 'signature', 'userHandle']) {
    if (r[key]) response[key] = bufToB64url(r[key]);
  }
  return { id: cred.id, rawId: bufToB64url(cred.rawId), type: cred.type, response, clientExtensionResults: {} };
};

const postJson = async <T>(path: string, body?: unknown): Promise<T> => {
  const res = await apiFetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new PasskeyError(res.status, typeof data.detail === 'string' ? data.detail : '');
  }
  return res.json() as Promise<T>;
};

export class PasskeyError extends Error {
  constructor(public status: number, public detail: string) {
    super(detail || `HTTP ${status}`);
  }
}

export const passkeysSupported = (): boolean =>
  typeof window !== 'undefined' && !!window.PublicKeyCredential && !!navigator.credentials;

export const fetchAuthStatus = async (): Promise<AuthStatus> => {
  const res = await apiFetch('/v1/auth/status');
  if (!res.ok) throw new PasskeyError(res.status, '');
  return res.json();
};

export const loginWithPasskey = async (): Promise<void> => {
  const opts = await postJson<any>('/v1/auth/login/options');
  const cred = (await navigator.credentials.get(decodeRequest(opts))) as PublicKeyCredential | null;
  if (!cred) throw new PasskeyError(0, '');
  const res = await postJson<{ token: string }>('/v1/auth/login/verify', { credential: encodeCredential(cred) });
  localStorage.setItem(SESSION_KEY, res.token);
};

export const registerPasskey = async (label: string): Promise<void> => {
  const opts = await postJson<any>('/v1/auth/register/options');
  const cred = (await navigator.credentials.create(decodeCreation(opts))) as PublicKeyCredential | null;
  if (!cred) throw new PasskeyError(0, '');
  await postJson('/v1/auth/register/verify', { credential: encodeCredential(cred), label });
};

export const listPasskeys = async (): Promise<PasskeyInfo[]> => {
  const res = await apiFetch('/v1/auth/passkeys');
  if (!res.ok) throw new PasskeyError(res.status, '');
  return (await res.json()).passkeys;
};

export const removePasskey = async (id: string): Promise<void> => {
  const res = await apiFetch(`/v1/auth/passkeys/${encodeURIComponent(id)}`, { method: 'DELETE' });
  if (!res.ok) throw new PasskeyError(res.status, '');
};

export const logoutSession = async (): Promise<void> => {
  await apiFetch('/v1/auth/logout', { method: 'POST' }).catch(() => undefined);
  localStorage.removeItem(SESSION_KEY);
};
