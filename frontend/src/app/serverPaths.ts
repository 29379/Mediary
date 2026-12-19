// Paths the FastAPI server answers itself. The PWA service worker must not serve the app shell
// for them (S1.3: /docs showed the app's "Not found"), and the dev server proxies them.

export const SERVER_PATHS = ['/api', '/docs', '/redoc', '/openapi.json'] as const;

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/** Workbox `navigateFallbackDenylist`: each server path itself and everything below it. */
export const NAVIGATE_FALLBACK_DENYLIST: RegExp[] = SERVER_PATHS.map(
  (path) => new RegExp(`^${escapeRegExp(path)}(?:/|$)`),
);
