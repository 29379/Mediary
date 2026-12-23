// The MEDIUM the user last worked with (README §11): one choice shared by the library, the
// dashboards, QUICK-ADD and the tier lists and remembered in the browser, so the next page
// opens on it (e.g. Quick-add from the Albums table adds albums).
import type { Medium } from '../api/client.ts';
import { readStoredValue, useStoredState } from './useStoredState.ts';

export const CURRENT_MEDIUM_KEY = 'mediary.medium';

/** The remembered MEDIUM when the page offers it, else `fallback`. */
export function readCurrentMedium(allowed: readonly Medium[], fallback: Medium = 'game'): Medium {
  return readStoredValue<Medium>(CURRENT_MEDIUM_KEY, fallback, allowed);
}

export function rememberMedium(medium: Medium): void {
  try {
    window.localStorage.setItem(CURRENT_MEDIUM_KEY, medium);
  } catch {
    // Storage unavailable (private mode): nothing to remember.
  }
}

/** The shared MEDIUM as a state of a page that offers `allowed`. */
export function useCurrentMedium(
  allowed: readonly Medium[],
  fallback: Medium = 'game',
): [Medium, (medium: Medium) => void] {
  return useStoredState<Medium>(CURRENT_MEDIUM_KEY, fallback, allowed);
}
