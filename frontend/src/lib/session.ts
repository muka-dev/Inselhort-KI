import { fetchAuthStatus, resolveApiUrl, setLoginEnabled, CSRF_HEADER, type AuthStatus } from './api';

export type { AuthStatus };
export { fetchAuthStatus as getAuthStatus };

export const FAIL_MESSAGE = 'Anmeldung fehlgeschlagen.';
export const LOCK_MESSAGE = 'Zu viele Fehlversuche. Bitte später erneut versuchen.';
export const NETWORK_MESSAGE = 'Server nicht erreichbar.';

export class LoginError extends Error {
  locked: boolean;
  constructor(message: string, locked = false) {
    super(message);
    this.name = 'LoginError';
    this.locked = locked;
  }
}

/** Meldet an. Die Fehlermeldung ist bewusst allgemein (kein Hinweis aufs Feld). */
export async function login(username: string, password: string, code: string): Promise<void> {
  let res: Response;
  try {
    res = await fetch(resolveApiUrl('/auth/login'), {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', [CSRF_HEADER]: '1' },
      body: JSON.stringify({ username, password, code }),
    });
  } catch {
    throw new LoginError(NETWORK_MESSAGE);
  }
  if (res.status === 429) throw new LoginError(LOCK_MESSAGE, true);
  if (!res.ok) throw new LoginError(FAIL_MESSAGE);
  setLoginEnabled(true);
}

export async function logout(): Promise<void> {
  try {
    await fetch(resolveApiUrl('/auth/logout'), {
      method: 'POST',
      credentials: 'include',
      headers: { [CSRF_HEADER]: '1' },
    });
  } finally {
    window.location.assign('/login');
  }
}

/** true, wenn eine gültige Sitzung besteht. Bei ausgeschaltetem Login false. */
export async function isLoggedIn(): Promise<boolean> {
  return (await fetchAuthStatus()).authenticated;
}

// Re-Export für Tests/Aufrufer, die den Header-Namen brauchen
export { CSRF_HEADER };
