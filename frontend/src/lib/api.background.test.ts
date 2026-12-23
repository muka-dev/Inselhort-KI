import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

// Hintergrundabfragen dürfen weder die Sitzung noch die Auto-Sperre verlängern.
const HEADER = 'X-OpenJarvis-Background';
const fetchMock = vi.fn<typeof fetch>();
const listeners: Record<string, () => void> = {};

const sentHeader = (): string | undefined =>
  (fetchMock.mock.lastCall?.[1]?.headers as Record<string, string>)[HEADER];

beforeEach(() => {
  vi.resetModules();
  vi.useFakeTimers();
  fetchMock.mockReset();
  fetchMock.mockResolvedValue(new Response('{}'));
  vi.stubGlobal('fetch', fetchMock);
  vi.stubGlobal('window', {
    addEventListener: (type: string, fn: () => void) => { listeners[type] = fn; },
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('sessionFetch', () => {
  it('marks reads as background once the user has been idle for a minute', async () => {
    const { sessionFetch } = await import('./api');
    await sessionFetch('/v1/savings');
    expect(sentHeader()).toBeUndefined();
    vi.advanceTimersByTime(61_000);
    await sessionFetch('/v1/savings');
    expect(sentHeader()).toBe('1');
    listeners.keydown();
    await sessionFetch('/v1/savings');
    expect(sentHeader()).toBeUndefined();
  });

  it('never marks changing requests as background', async () => {
    const { sessionFetch } = await import('./api');
    vi.advanceTimersByTime(61_000);
    await sessionFetch('/v1/chat/completions', { method: 'POST' });
    expect(sentHeader()).toBeUndefined();
  });
});
