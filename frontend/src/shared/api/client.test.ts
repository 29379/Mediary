import { describe, expect, it, vi } from 'vitest';

import { fakeApi } from './__fixtures__/fakeApi.ts';
import { ApiError, apiGet, apiRequest, buildUrl, fillPath } from './client.ts';

describe('api client', () => {
  it('builds query strings without empty values', () => {
    expect(buildUrl('/api/library', { medium: 'game', view: null, policy: undefined })).toBe(
      '/api/library?medium=game',
    );
    expect(buildUrl('/api/library')).toBe('/api/library');
  });

  it('raises ApiError with the server detail', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(Response.json({ detail: 'unknown policy' }, { status: 404 }))),
    );

    const error = await apiGet('/api/library', { policy: 'x' }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 404, message: 'unknown policy' });
  });

  it('fills path parameters, URL-encoded', () => {
    expect(fillPath('/api/entries/{entry_id}/pin', { entry_id: 'a b' })).toBe(
      '/api/entries/a%20b/pin',
    );
    expect(() => fillPath('/api/entries/{entry_id}', {})).toThrow('entry_id');
  });

  it('sends JSON bodies and joins validation messages', async () => {
    const { calls } = fakeApi({
      'PATCH /api/entries/*': { id: 'e1' },
      'POST /api/views': Response.json(
        { detail: [{ msg: 'Field required' }, { msg: 'Too short' }] },
        { status: 422 },
      ),
    });

    await apiRequest('patch', '/api/entries/{entry_id}', {
      params: { entry_id: 'e1' },
      body: { priority: 2 },
    });
    expect(calls[0]).toMatchObject({
      method: 'PATCH',
      path: '/api/entries/e1',
      body: { priority: 2 },
    });

    const error = await apiRequest('post', '/api/views', { body: { name: '' } as never }).catch(
      (e: unknown) => e,
    );
    expect(error).toMatchObject({ status: 422, message: 'Field required; Too short' });
  });
});
