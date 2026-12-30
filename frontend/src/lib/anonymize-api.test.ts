import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.fn();
vi.mock('./api', () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }));

import { anonymizeText, restoreText, deleteAnonymization } from './anonymize-api';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

describe('anonymize-api', () => {
  beforeEach(() => apiFetch.mockReset());

  it('sends text and terms to /v1/anonymize', async () => {
    apiFetch.mockResolvedValue(json({ id: 'a', text: '[E-MAIL_1]', counts: { 'E-MAIL': 1 }, review_required: true }));
    const r = await anonymizeText('max@x.de', ['Max']);
    expect(apiFetch).toHaveBeenCalledWith('/v1/anonymize', expect.objectContaining({ method: 'POST' }));
    const body = JSON.parse(apiFetch.mock.calls[0][1].body);
    expect(body).toEqual({ text: 'max@x.de', terms: ['Max'] });
    expect(r.review_required).toBe(true);
  });

  it('restores text by id', async () => {
    apiFetch.mockResolvedValue(json({ text: 'Hallo' }));
    expect(await restoreText('abc', '[NAME_1]')).toBe('Hallo');
    expect(apiFetch.mock.calls[0][0]).toBe('/v1/anonymize/abc/restore');
  });

  it('surfaces backend detail on error', async () => {
    apiFetch.mockResolvedValue(json({ detail: 'Unbekannte Anonymisierung' }, 404));
    await expect(restoreText('x', 't')).rejects.toThrow('Unbekannte Anonymisierung');
  });

  it('deletes by id', async () => {
    apiFetch.mockResolvedValue(json({ deleted: true }));
    await deleteAnonymization('abc');
    expect(apiFetch).toHaveBeenCalledWith('/v1/anonymize/abc', { method: 'DELETE' });
  });
});
