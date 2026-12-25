// Query-key prefixes shared across features, so a write in one feature refreshes the cached
// views of another (a library edit must reach the entry page and the dashboards, S13.11).
import type { QueryClient } from '@tanstack/react-query';

export const LIBRARY_KEY = ['library'] as const;
export const ENTRY_KEY = 'entry';
export const HALL_OF_FAME_KEY = 'hall-of-fame';
export const DASHBOARDS_KEY = 'dashboards';
export const IMPORT_REVIEW_KEY = ['import-review'] as const;
export const COVERS_KEY = 'covers';
/** The Wanted page (stage 31): every want line. */
export const WANTED_KEY = 'wanted';
/** The PLATFORMS list (pickers, the Platforms settings page). */
export const PLATFORMS_KEY = ['platforms'] as const;
/** The SHOPPING LIST (stage 32): shops, items, price offers. */
export const SHOPPING_KEY = 'shopping';
/** FRIENDS (stages 41-42): the list, a friend's library, widgets and comparison with me. */
export const FRIENDS_KEY = 'friends';
/** PICK PARTY (stage 44): the setup's candidate list (Backlog + Paused entries). */
export const PICK_PARTY_KEY = 'pick-party';
/** IMPORT REVIEW's "Sessions to tidy": no PERIOD or UNSPLIT ratings (24/12/2026). */
export const TIDY_SESSIONS_KEY = ['tidy-sessions'] as const;
/** Every PERIOD (yearly ones come and go with sessions, so library writes refresh it). */
export const PERIODS_KEY = ['periods'] as const;
/** DELETED ENTRIES (stage 48): Settings → Deleted by you; an entry delete adds one. */
export const DELETED_ENTRIES_KEY = ['deleted-entries'] as const;

/** Everything derived from entries, sessions, want lines and the HALL OF FAME (the SHOPPING
 * LIST shows want lines and entry titles, so it follows them). */
export const LIBRARY_DATA_KEYS: readonly (readonly unknown[])[] = [
  LIBRARY_KEY,
  [ENTRY_KEY],
  [HALL_OF_FAME_KEY],
  [DASHBOARDS_KEY],
  [WANTED_KEY],
  [SHOPPING_KEY],
  [FRIENDS_KEY], // the comparison and "in my library" marks follow my data
  [PICK_PARTY_KEY], // the setup lists Backlog + Paused entries
  TIDY_SESSIONS_KEY, // the Import review page lists sessions missing a PERIOD or a split
  PERIODS_KEY, // a dated session can create or prune a yearly PERIOD
  DELETED_ENTRIES_KEY, // deleting an entry records it (stage 48)
];

/** Marks every view of the library data stale; the ones on screen refetch at once. */
export function refreshLibraryData(
  client: QueryClient,
  keys: readonly (readonly unknown[])[] = LIBRARY_DATA_KEYS,
): Promise<unknown> {
  return Promise.all(keys.map((queryKey) => client.invalidateQueries({ queryKey: [...queryKey] })));
}
