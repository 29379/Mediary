import { useQuery } from '@tanstack/react-query';

import { apiGet, type LibraryQuery } from '../../shared/api/client.ts';

export function libraryQueryKey(query: LibraryQuery): readonly unknown[] {
  return ['library', query];
}

/** `enabled` false waits (e.g. until the PERIOD filter knows its PERIOD). */
export function useLibrary(query: LibraryQuery, enabled = true) {
  return useQuery({
    queryKey: libraryQueryKey(query),
    enabled,
    queryFn: ({ signal }) => apiGet('/api/library', query, signal),
  });
}
