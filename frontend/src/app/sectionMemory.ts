// The last page seen in each section of the navigation (README §11), remembered in the
// browser: the sidebar's "Library" goes back to the Albums table and its VIEW, "Dashboards"
// to YEAR IN REVIEW, and so on. A link to the section the user is already in goes to its start.
import { useEffect } from 'react';
import { useLocation } from 'react-router';

import type { NavItem } from './navigation.ts';

export const SECTION_MEMORY_KEY = 'mediary.lastPages';

type Remembered = Readonly<Record<string, string>>;

/** The section (a nav item's `to`) a path belongs to, or null (e.g. an entry page). */
export function sectionOf(pathname: string, sections: readonly string[]): string | null {
  return sections.find((to) => pathname === to || pathname.startsWith(`${to}/`)) ?? null;
}

/** Where a nav link points: its start inside its own section, else the last page seen there. */
export function navTarget(to: string, current: string | null, remembered: Remembered): string {
  return current === to ? to : (remembered[to] ?? to);
}

function readRemembered(): Remembered {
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

/** Records the current page under its section and gives each nav item its target. Only the
 * other sections' pages are read, and those can't change while the user is in this one. */
export function useSectionMemory(items: readonly NavItem[]): (item: NavItem) => string {
  const { pathname, search } = useLocation();
  const current = sectionOf(
    pathname,
    items.map((item) => item.to),
  );
  const page = `${pathname}${search}`;

  useEffect(() => {
    if (current === null) {
      return;
    }
    const remembered = readRemembered();
    if (remembered[current] === page) {
      return;
    }
    try {
      window.localStorage.setItem(
        SECTION_MEMORY_KEY,
        JSON.stringify({ ...remembered, [current]: page }),
      );
    } catch {
      // Storage unavailable (private mode): nothing to remember.
    }
  }, [current, page]);

  const remembered = readRemembered();
  return (item) => navTarget(item.to, current, remembered);
}
