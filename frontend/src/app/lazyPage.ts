// Lazy pages that survive a rebuild (fix for "entering the dashboard sometimes freezes the
// app", 23/12/2026). After `npm run build` the chunk names change: a tab still running the old
// app (or the PWA serving its cached index.html while the new service worker cleans the old
// chunks) then fails to import the dashboards chunk, and without a boundary React unmounts the
// whole app until a manual refresh. A failed chunk import now reloads the page once, which
// loads the new build; if it fails again, `LazyBoundary` shows the error with a Reload button.
import { lazy, type ComponentType } from 'react';

export const RELOAD_KEY = 'mediary.chunk-reload';
/** A second failure within this window is not reloaded again (no reload loop). */
export const RELOAD_WINDOW_MS = 60_000;

export interface ReloadDeps {
  readonly storage: Pick<Storage, 'getItem' | 'setItem'> | null;
  readonly reload: () => void;
  readonly now: () => number;
}

function browserDeps(): ReloadDeps {
  let storage: ReloadDeps['storage'];
  try {
    storage = window.sessionStorage;
  } catch {
    storage = null; // storage blocked (private mode): never reload automatically
  }
  return {
    storage,
    reload: () => {
      window.location.reload();
    },
    now: () => Date.now(),
  };
}

/** Reload the page for a stale chunk, unless one was already tried within the window.
 * Returns whether it reloaded. */
export function reloadForStaleChunk(deps: ReloadDeps = browserDeps()): boolean {
  const last = Number(deps.storage?.getItem(RELOAD_KEY) ?? 0);
  const now = deps.now();
  if (deps.storage === null || now - last < RELOAD_WINDOW_MS) {
    return false;
  }
  deps.storage.setItem(RELOAD_KEY, String(now));
  deps.reload();
  return true;
}

/** `React.lazy` whose failed import reloads the page once (then the boundary shows the error). */
export function lazyPage<T extends ComponentType>(
  load: () => Promise<{ default: T }>,
  deps?: ReloadDeps,
) {
  return lazy(async () => {
    try {
      return await load();
    } catch (error) {
      if (reloadForStaleChunk(deps)) {
        // The page is going away; never settle, so nothing renders an error meanwhile.
        return new Promise<{ default: T }>(() => undefined);
      }
      throw error;
    }
  });
}

/** Vite's own signal for a failed dynamic import (its preload helper), handled the same way. */
export function listenForPreloadErrors(target: Window = window): () => void {
  const onError = (event: Event) => {
    if (reloadForStaleChunk()) {
      event.preventDefault();
    }
  };
  target.addEventListener('vite:preloadError', onError);
  return () => {
    target.removeEventListener('vite:preloadError', onError);
  };
}
