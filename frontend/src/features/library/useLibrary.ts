import { useQuery } from '@tanstack/react-query';

import { apiGet, type LibraryQuery } from '../../shared/api/client.ts';

export function libraryQueryKey(query: LibraryQuery): readonly unknown[] {
  return ['library', query];
}

export function useLibrary(query: LibraryQuery) {
  return useQuery({
    queryKey: libraryQueryKey(query),
    queryFn: ({ signal }) => apiGet('/api/library', query, signal),
  });
}
