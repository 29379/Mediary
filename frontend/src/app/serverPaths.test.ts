import { describe, expect, it } from 'vitest';

import { NAVIGATE_FALLBACK_DENYLIST } from './serverPaths.ts';

const denied = (path: string) => NAVIGATE_FALLBACK_DENYLIST.some((pattern) => pattern.test(path));

describe('NAVIGATE_FALLBACK_DENYLIST', () => {
  it('lets the API reference and the API through to the server (S1.3)', () => {
    for (const path of [
      '/docs',
      '/docs/oauth2-redirect',
      '/redoc',
      '/openapi.json',
      '/api/health',
    ]) {
      expect(denied(path)).toBe(true);
    }
  });

  it('keeps the app shell for client-side routes', () => {
    for (const path of ['/', '/settings', '/entries/abc', '/documents', '/apiary']) {
      expect(denied(path)).toBe(false);
    }
  });
});
