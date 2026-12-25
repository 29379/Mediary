// Where an entry page's "Go back" returns to (ADR-0022): the last page outside the entry pages,
// with React Router's history index, so Back jumps to that exact history entry (and the shell's
// scroll memory restores its position), also after a merge or a link to another entry.
import { useEffect } from 'react';
import { useLocation } from 'react-router';

export const RETURN_POINT_KEY = 'mediary.returnPoint';

export interface ReturnPoint {
  readonly path: string;
  readonly idx: number;
}

/** Detail pages: an entry page never becomes a return point. */
export function isDetailPage(pathname: string): boolean {
  return pathname.startsWith('/entries/');
}

/** React Router's index of the current history entry (`BrowserRouter` keeps it in
 * `history.state.idx`), or null where there is none (a memory router, a foreign entry). */
export function historyIndex(): number | null {
  const state: unknown = window.history.state;
  if (state === null || typeof state !== 'object' || !('idx' in state)) {
    return null;
  }
  const { idx } = state;
  return typeof idx === 'number' && Number.isInteger(idx) ? idx : null;
}

export function readReturnPoint(): ReturnPoint | null {
  try {
    const parsed: unknown = JSON.parse(window.sessionStorage.getItem(RETURN_POINT_KEY) ?? 'null');
    if (parsed === null || typeof parsed !== 'object') {
      return null;
    }
    const { path, idx } = parsed as Record<string, unknown>;
    return typeof path === 'string' &&
      path.startsWith('/') &&
      !path.startsWith('//') &&
      typeof idx === 'number'
      ? { path, idx }
      : null;
  } catch {
    return null;
  }
}

export function recordReturnPoint(point: ReturnPoint): void {
  try {
    window.sessionStorage.setItem(RETURN_POINT_KEY, JSON.stringify(point));
  } catch {
    // Storage unavailable: the entry page shows its Library link instead.
  }
}

/** How far back the return point is (a negative step for `navigate`), or null when it isn't
 * behind the current history entry (the entry was opened directly or in a new tab). */
export function backDelta(point: ReturnPoint | null, current: number | null): number | null {
  if (point === null || current === null || point.idx >= current) {
    return null;
  }
  return point.idx - current;
}

/** In the shell: every page outside the entry pages becomes the return point. */
export function useReturnPoint(): void {
  const { pathname, search, key } = useLocation();
  useEffect(() => {
    const idx = historyIndex();
    if (!isDetailPage(pathname) && idx !== null) {
      recordReturnPoint({ path: `${pathname}${search}`, idx });
    }
  }, [pathname, search, key]);
}

/** On an entry page: the step back to the return point, or null. */
export function useBackStep(): number | null {
  useLocation(); // re-read after every navigation
  return backDelta(readReturnPoint(), historyIndex());
}
