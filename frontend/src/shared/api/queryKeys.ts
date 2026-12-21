// Query-key prefixes shared across features, so a write in one feature refreshes the cached
// views of another (a library edit must reach the entry page and the dashboards, S13.11).
import type { QueryClient } from '@tanstack/react-query';

export const LIBRARY_KEY = ['library'] as const;
export const ENTRY_KEY = 'entry';
export const HALL_OF_FAME_KEY = 'hall-of-fame';
export const DASHBOARDS_KEY = 'dashboards';
export const IMPORT_REVIEW_KEY = ['import-review'] as const;
export const COVERS_KEY = 'covers';

/** Everything derived from entries, sessions and the HALL OF FAME. */
export const LIBRARY_DATA_KEYS: readonly (readonly unknown[])[] = [
  LIBRARY_KEY,
  [ENTRY_KEY],
  [HALL_OF_FAME_KEY],
  [DASHBOARDS_KEY],
];

/** Marks every view of the library data stale; the ones on screen refetch at once. */
export function refreshLibraryData(
  client: QueryClient,
  keys: readonly (readonly unknown[])[] = LIBRARY_DATA_KEYS,
): Promise<unknown> {
  return Promise.all(keys.map((queryKey) => client.invalidateQueries({ queryKey: [...queryKey] })));
}
