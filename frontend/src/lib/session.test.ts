import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const fetchMock = vi.fn<typeof fetch>();
const assign = vi.fn();

class MemoryStorage {
  private store = new Map<string, string>();
  getItem(k: string) { return this.store.has(k) ? (this.store.get(k) as string) : null; }
  setItem(k: string, v: string) { this.store.set(k, String(v)); }
  removeItem(k: string) { this.store.delete(k); }
  clear() { this.store.clear(); }
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv('VITE_SUPABASE_ANON_KEY', 'test-anon-key');
  fetchMock.mockReset();
  assign.mockReset();
  globalThis.fetch = fetchMock;
  (globalThis as unknown as { localStorage: MemoryStorage }).localStorage = new MemoryStorage();
  vi.stubGlobal('window', { location: { pathname: '/', href: 'http://localhost/', assign } });
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('session', () => {
  it('login posts credentials with credentials include', async () => {
    fetchMock.mockResolvedValueOnce(json({ username: 'anna' }));
    const { login } = await import('./session');
    await login('anna', 'geheim', '123456');
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain('/auth/login');
    expect(init?.method).toBe('POST');
    expect(init?.credentials).toBe('include');
    expect(JSON.parse(String(init?.body))).toEqual({ username: 'anna', password: 'geheim', code: '123456' });
  });

  it('login failure message is generic', async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: 'Anmeldung fehlgeschlagen.' }, 401));
    const { login } = await import('./session');
    await expect(login('a', 'b', 'c')).rejects.toThrow('Anmeldung fehlgeschlagen.');
  });

  it('429 yields the locked message', async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: 'x' }, 429));
    const { login, LOCK_MESSAGE } = await import('./session');
    await expect(login('a', 'b', 'c')).rejects.toMatchObject({ message: LOCK_MESSAGE, locked: true });
  });

  it('isLoggedIn is false on 401', async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: 'Anmeldung erforderlich' }, 401));
    const { isLoggedIn } = await import('./session');
    expect(await isLoggedIn()).toBe(false);
  });

  it('isLoggedIn is true with valid session', async () => {
    fetchMock.mockResolvedValueOnce(json({ login_enabled: true, authenticated: true, username: 'anna' }));
    const { isLoggedIn } = await import('./session');
    expect(await isLoggedIn()).toBe(true);
  });

  it('api fetch redirects to /login on 401', async () => {
    fetchMock
      .mockResolvedValueOnce(json({ login_enabled: true, authenticated: false, username: null }))
      .mockResolvedValueOnce(json({ detail: 'Anmeldung erforderlich' }, 401));
    const { fetchAuthStatus, apiFetch } = await import('./api');
    await fetchAuthStatus();
    const res = await apiFetch('/v1/models');
    expect(res.status).toBe(401);
    expect(assign).toHaveBeenCalledWith('/login');
  });

  it('api fetch does not redirect when already on /login', async () => {
    vi.stubGlobal('window', { location: { pathname: '/login', href: 'http://localhost/login', assign } });
    fetchMock
      .mockResolvedValueOnce(json({ login_enabled: true, authenticated: false, username: null }))
      .mockResolvedValueOnce(json({ detail: 'Anmeldung erforderlich' }, 401));
    const { fetchAuthStatus, apiFetch } = await import('./api');
    await fetchAuthStatus();
    await apiFetch('/v1/models');
    expect(assign).not.toHaveBeenCalled();
  });

  it('a bad API key keeps the old behaviour (no redirect)', async () => {
    localStorage.setItem('openjarvis-settings', JSON.stringify({ apiKey: 'falsch' }));
    fetchMock
      .mockResolvedValueOnce(json({ login_enabled: true, authenticated: false, username: null }))
      .mockResolvedValueOnce(json({ detail: 'Invalid API key' }, 401));
    const { fetchAuthStatus, apiFetch } = await import('./api');
    await fetchAuthStatus();
    const res = await apiFetch('/v1/models');
    expect(res.status).toBe(401);
    expect(assign).not.toHaveBeenCalled();
  });

  it('sends the CSRF header on POST but not on GET', async () => {
    fetchMock.mockImplementation(async () => json({}));
    const { apiFetch } = await import('./api');
    await apiFetch('/v1/x', { method: 'POST', body: '{}' });
    await apiFetch('/v1/x');
    const post = fetchMock.mock.calls[0][1]!.headers as Record<string, string>;
    const get = fetchMock.mock.calls[1][1]!.headers as Record<string, string>;
    expect(post['X-OpenJarvis-CSRF']).toBe('1');
    expect(get['X-OpenJarvis-CSRF']).toBeUndefined();
    expect(fetchMock.mock.calls[0][1]!.credentials).toBe('include');
  });

  it('login disabled (404 on status) leaves app behaviour unchanged', async () => {
    fetchMock
      .mockResolvedValueOnce(json({ detail: 'Not Found' }, 404))
      .mockResolvedValueOnce(json({ detail: 'Missing Authorization header' }, 401));
    const { fetchAuthStatus, apiFetch } = await import('./api');
    expect(await fetchAuthStatus()).toEqual({ loginEnabled: false, authenticated: false, username: null });
    const res = await apiFetch('/v1/models');
    expect(res.status).toBe(401);
    expect(assign).not.toHaveBeenCalled();
  });

  it('login disabled when status is unreachable', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('offline'));
    const { fetchAuthStatus } = await import('./api');
    expect((await fetchAuthStatus()).loginEnabled).toBe(false);
  });
});

describe('raw fetch call sites', () => {
  it('streamChat sends CSRF header and credentials include', async () => {
    fetchMock.mockResolvedValueOnce(new Response('data: [DONE]\n\n', { status: 200 }));
    const { streamChat } = await import('./sse');
    for await (const _ of streamChat({ model: 'm', messages: [] } as never)) { void _; }
    const init = fetchMock.mock.calls[0][1]!;
    expect((init.headers as Record<string, string>)['X-OpenJarvis-CSRF']).toBe('1');
    expect(init.credentials).toBe('include');
  });

  it('streamChat redirects to /login on 401 when login is enabled', async () => {
    fetchMock
      .mockResolvedValueOnce(json({ login_enabled: true, authenticated: false, username: null }))
      .mockResolvedValueOnce(json({ detail: 'Anmeldung erforderlich' }, 401));
    const { fetchAuthStatus } = await import('./api');
    const { streamChat } = await import('./sse');
    await fetchAuthStatus();
    await expect(
      (async () => { for await (const _ of streamChat({ model: 'm', messages: [] } as never)) { void _; } })(),
    ).rejects.toThrow('401');
    expect(assign).toHaveBeenCalledWith('/login');
  });

  it('upload (sessionFetch POST with FormData) sends CSRF and credentials', async () => {
    fetchMock.mockResolvedValueOnce(json({}));
    const { sessionFetch, authHeaders } = await import('./api');
    await sessionFetch('/v1/connectors/upload/ingest/files', {
      method: 'POST', headers: authHeaders(), body: new FormData(),
    });
    const init = fetchMock.mock.calls[0][1]!;
    expect((init.headers as Record<string, string>)['X-OpenJarvis-CSRF']).toBe('1');
    expect(init.credentials).toBe('include');
  });

  it('desktop api DELETE sends CSRF and credentials', async () => {
    fetchMock.mockResolvedValueOnce(json({}));
    const mod = await import('../components/Desktop/lib/api');
    await mod.deleteManagedAgent('http://localhost:8000', 'a1');
    const init = fetchMock.mock.calls[0][1]!;
    expect(init.method).toBe('DELETE');
    expect((init.headers as Record<string, string>)['X-OpenJarvis-CSRF']).toBe('1');
    expect(init.credentials).toBe('include');
  });
});

describe('status unknown vs disabled', () => {
  it('timeout/network error is reported unknown and not cached as disabled', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('offline'));
    const { fetchAuthStatus, getLoginEnabled } = await import('./api');
    const st = await fetchAuthStatus();
    expect(st.unknown).toBe(true);
    expect(getLoginEnabled()).toBeNull();
  });

  it('401 with unknown status re-queries once and redirects', async () => {
    fetchMock
      .mockResolvedValueOnce(json({ detail: 'Anmeldung erforderlich' }, 401))
      .mockResolvedValueOnce(json({ login_enabled: true, authenticated: false, username: null }));
    const { apiFetch } = await import('./api');
    await apiFetch('/v1/models');
    expect(assign).toHaveBeenCalledWith('/login');
  });

  it('404 is cached as disabled', async () => {
    fetchMock.mockResolvedValueOnce(json({}, 404));
    const { fetchAuthStatus, getLoginEnabled } = await import('./api');
    await fetchAuthStatus();
    expect(getLoginEnabled()).toBe(false);
  });
});
