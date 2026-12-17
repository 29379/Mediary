import { describe, expect, it, vi } from 'vitest';

import { ApiError, apiGet, buildUrl } from './client.ts';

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
});
