// The window's scroll position per history entry (ADR-0022, stage 47). `BrowserRouter` has no
// scroll restoration, so the shell keeps it: back / forward (and a reload) return to where the
// page was left, retrying while its data loads, and a push to another page starts at the top.
import { useEffect, useLayoutEffect, useRef } from 'react';
import { useLocation, useNavigationType } from 'react-router';

import { readSessionMap, withEntry, writeSessionMap } from '../shared/ui/sessionMap.ts';

export const SCROLL_MEMORY_KEY = 'mediary.scroll';
const LIMIT = 100;
/** How long a restore waits for the page to grow tall enough. */
export const RESTORE_MS = 5000;
const RETRY_MS = 50;
/** Any of these means the user scrolls by hand, so a pending restore stops. */
const USER_INPUT = ['wheel', 'touchstart', 'keydown', 'mousedown'] as const;

const isNumber = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);

export function readScrollPositions(): Map<string, number> {
  return readSessionMap(SCROLL_MEMORY_KEY, isNumber);
}

function maxScroll(): number {
  return Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
}

/** Scrolls to `y` now and again until the page is tall enough or `timeoutMs` passed; user input
 * stops it. Returns the stop function. */
export function restoreScroll(y: number, timeoutMs: number = RESTORE_MS): () => void {
  const deadline = Date.now() + timeoutMs;
  let timer: number | undefined;
  const stop = () => {
    window.clearTimeout(timer);
    USER_INPUT.forEach((type) => {
      window.removeEventListener(type, stop);
    });
  };
  const attempt = () => {
    const reachable = maxScroll();
    window.scrollTo(0, Math.min(y, reachable));
    if (reachable >= y || Date.now() >= deadline) {
      stop();
    } else {
      timer = window.setTimeout(attempt, RETRY_MS);
    }
  };
  USER_INPUT.forEach((type) => {
    window.addEventListener(type, stop, { passive: true });
  });
  attempt();
  return stop;
}

export function useScrollMemory(): void {
  const { key, pathname } = useLocation();
  const navigation = useNavigationType();
  const positions = useRef<Map<string, number> | null>(null);
  const currentKey = useRef(key);
  const lastPath = useRef<string | null>(null);

  useEffect(() => {
    const before = window.history.scrollRestoration;
    window.history.scrollRestoration = 'manual';
    const persist = () => {
      if (positions.current !== null) {
        writeSessionMap(SCROLL_MEMORY_KEY, positions.current);
      }
    };
    const onScroll = () => {
      positions.current = withEntry(
        positions.current ?? readScrollPositions(),
        currentKey.current,
        window.scrollY,
        LIMIT,
      );
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('pagehide', persist);
    return () => {
      persist();
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('pagehide', persist);
      window.history.scrollRestoration = before;
    };
  }, []);

  // A layout effect: the scroll event the new page's height causes is dispatched later, so it
  // is counted for the new history entry, never the one just left.
  useLayoutEffect(() => {
    currentKey.current = key;
    const samePage = lastPath.current === pathname;
    lastPath.current = pathname;
    positions.current ??= readScrollPositions();
    writeSessionMap(SCROLL_MEMORY_KEY, positions.current);
    if (navigation === 'POP') {
      const y = positions.current.get(key);
      return y === undefined ? undefined : restoreScroll(y);
    }
    if (navigation === 'PUSH' && !samePage) {
      window.scrollTo(0, 0);
    }
    return undefined;
  }, [key, pathname, navigation]);
}
