// The last page seen in each navigation section (README §11, `app/sectionMemory.ts`), as kept
// in the browser. Shared so a page can forget itself when its item is gone (K.26).
import { useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router';

import { ApiError } from '../api/client.ts';

export const SECTION_MEMORY_KEY = 'mediary.lastPages';

export type Remembered = Readonly<Record<string, string>>;

export function readRemembered(): Remembered {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(SECTION_MEMORY_KEY) ?? '{}');
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return {};
    }
    return Object.fromEntries(
      Object.entries(parsed).filter(
        (pair): pair is [string, string] =>
          typeof pair[1] === 'string' && pair[1].startsWith('/') && !pair[1].startsWith('//'),
      ),
    );
  } catch {
    return {};
  }
}

/** Forgets `page` wherever it is remembered (a deleted tier list, side dataset, friend). */
export function forgetPage(page: string): void {
  const remembered = readRemembered();
  const kept = Object.fromEntries(Object.entries(remembered).filter(([, seen]) => seen !== page));
  if (Object.keys(kept).length === Object.keys(remembered).length) {
    return;
  }
  try {
    window.localStorage.setItem(SECTION_MEMORY_KEY, JSON.stringify(kept));
  } catch {
    // Storage unavailable: nothing was remembered either.
  }
}

/** A page whose item is gone (its load answered 404) is forgotten, and the user goes to the
 * section's start (`sectionStart`) instead of an error (K.26, beta round). */
export function useLeaveMissingPage(error: unknown, sectionStart: string): void {
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const missing = error instanceof ApiError && error.status === 404;
  useEffect(() => {
    if (!missing) {
      return;
    }
    forgetPage(`${pathname}${search}`);
    void navigate(sectionStart, { replace: true });
  }, [missing, pathname, search, sectionStart, navigate]);
}
