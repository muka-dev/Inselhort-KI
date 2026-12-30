import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.fn();
vi.mock('./api', () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }));

import { classifyImageError, generateImage, getGpuQuote, ImageApiError } from './image-api';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

describe('image-api', () => {
  beforeEach(() => apiFetch.mockReset());

  it('local mode posts to /v1/images/generations and returns a PNG data URL', async () => {
    apiFetch.mockResolvedValue(json({ data: [{ b64_json: 'AAEC' }] }));
    const urls = await generateImage({ prompt: 'Leuchtturm', size: '512x512', mode: 'local' });
    expect(apiFetch.mock.calls[0][0]).toBe('/v1/images/generations');
    expect(urls).toEqual(['data:image/png;base64,AAEC']);
  });

  it('gpu mode posts confirm to /v1/images/gpu/generations', async () => {
    apiFetch.mockResolvedValue(json({ data: [] }));
    await generateImage({ prompt: 'x', size: '512x512', mode: 'gpu', confirm: true });
    expect(apiFetch.mock.calls[0][0]).toBe('/v1/images/gpu/generations');
    expect(JSON.parse(apiFetch.mock.calls[0][1].body).confirm).toBe(true);
  });

  it('loads the GPU quote', async () => {
    apiFetch.mockResolvedValue(json({ max_eur: 1.5, max_minutes: 10, server_type: 'gx', location: 'nbg1', billing: 'x' }));
    expect((await getGpuQuote()).max_eur).toBe(1.5);
    expect(apiFetch.mock.calls[0][0]).toBe('/v1/images/gpu/quote');
  });

  it('classifies backend answers into user-facing states', () => {
    expect(classifyImageError(503, 'GPU-Abruf ist deaktiviert')).toBe('disabled');
    expect(classifyImageError(503, 'Bild-Dienst nicht erreichbar: refused')).toBe('unreachable');
    expect(classifyImageError(409, 'Bitte Kosten bestätigen')).toBe('confirm');
    expect(classifyImageError(409, 'Ein GPU-Abruf läuft bereits')).toBe('busy');
    expect(classifyImageError(504, 'zu lang')).toBe('timeout');
    expect(classifyImageError(400, 'Prompt leer')).toBe('invalid');
    expect(classifyImageError(502, 'Ausgabe ist kein PNG')).toBe('backend');
  });

  it('throws ImageApiError with the classified kind', async () => {
    apiFetch.mockResolvedValue(json({ detail: 'Bildgenerierung ist deaktiviert' }, 503));
    const err = await generateImage({ prompt: 'x', size: '512x512', mode: 'local' }).catch((e) => e);
    expect(err).toBeInstanceOf(ImageApiError);
    expect(err.kind).toBe('disabled');
  });
});
