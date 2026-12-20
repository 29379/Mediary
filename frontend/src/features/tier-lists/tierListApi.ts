// TanStack Query hooks for TIER LISTS and RANKINGS (README §6). Every write returns the whole
// list, which replaces the cached one; the tray (candidates) and the overview refetch after it.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiRequest } from '../../shared/api/client.ts';
import { applyDrop, tierIdOf, TRAY, type Drop } from './layout.ts';
import type { TierList, TierTile } from './types.ts';

export const TIER_KEY = 'tier-lists';

const listKey = [TIER_KEY, 'list'] as const;

export function detailKey(listId: string): readonly unknown[] {
  return [TIER_KEY, listId, 'detail'];
}

export function candidatesKey(listId: string): readonly unknown[] {
  return [TIER_KEY, listId, 'candidates'];
}

export function useTierLists() {
  return useQuery({
    queryKey: listKey,
    queryFn: ({ signal }) => apiRequest('get', '/api/tier-lists', { signal }),
  });
}

export function useTierList(listId: string) {
  return useQuery({
    queryKey: detailKey(listId),
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/tier-lists/{list_id}', { params: { list_id: listId }, signal }),
  });
}

export function useCandidates(listId: string) {
  return useQuery({
    queryKey: candidatesKey(listId),
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/tier-lists/{list_id}/candidates', {
        params: { list_id: listId },
        signal,
      }),
  });
}

export function usePeriodChoices() {
  return useQuery({
    queryKey: ['periods'],
    queryFn: ({ signal }) => apiRequest('get', '/api/periods', { signal }),
    staleTime: Infinity,
  });
}

function useRefresh(listId: string) {
  const client = useQueryClient();
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: [...candidatesKey(listId)] }),
      client.invalidateQueries({ queryKey: listKey }),
    ]);
}

/** Run a write that answers with the whole list (tiers, scope, …), then refresh the tray. */
export function useTierListEdit(listId: string) {
  const client = useQueryClient();
  const refresh = useRefresh(listId);
  return useMutation({
    mutationFn: (task: () => Promise<TierList>) => task(),
    onSuccess: (list) => {
      client.setQueryData(detailKey(listId), list);
    },
    onSettled: refresh,
  });
}

/**
 * Place, move or take off a tile. The move shows at once (list and tray), then the server's list
 * replaces it; on an error the list is refetched.
 */
export function usePlace(listId: string) {
  const client = useQueryClient();
  const refresh = useRefresh(listId);
  return useMutation({
    mutationFn: (drop: Drop) =>
      drop.target === TRAY
        ? apiRequest('delete', '/api/tier-lists/{list_id}/placements/{entry_id}', {
            params: { list_id: listId, entry_id: drop.entryId },
          })
        : apiRequest('put', '/api/tier-lists/{list_id}/placements/{entry_id}', {
            params: { list_id: listId, entry_id: drop.entryId },
            body: { tier_id: tierIdOf(drop.target), position: drop.index },
          }),
    onMutate: async (drop) => {
      await client.cancelQueries({ queryKey: [...detailKey(listId)] });
      const list = client.getQueryData<TierList>(detailKey(listId));
      const tray = client.getQueryData<TierTile[]>(candidatesKey(listId)) ?? [];
      if (list) {
        client.setQueryData(detailKey(listId), applyDrop(list, tray, drop));
        if (drop.target !== TRAY) {
          client.setQueryData(
            candidatesKey(listId),
            tray.filter((tile) => tile.entry_id !== drop.entryId),
          );
        }
      }
    },
    onSuccess: (list) => {
      client.setQueryData(detailKey(listId), list);
    },
    onError: () => client.invalidateQueries({ queryKey: [...detailKey(listId)] }),
    onSettled: refresh,
  });
}

/** Delete a TIER LIST / RANKING: its cached copy goes and the overview refetches. */
export function useDeleteTierList() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (listId: string) =>
      apiRequest('delete', '/api/tier-lists/{list_id}', { params: { list_id: listId } }),
    onSuccess: async (_, listId) => {
      client.removeQueries({ queryKey: [TIER_KEY, listId] });
      await client.invalidateQueries({ queryKey: listKey });
    },
  });
}

/** Asks before deleting; the list name is in the question. */
export function confirmDeleteList(name: string): boolean {
  return window.confirm(`Delete “${name}”? Its tiers and placements go with it.`);
}

export interface ExportResult {
  readonly name: string;
  readonly url: string;
}

/** The export job's result (`{name, size, url}`), defensively read. */
export function parseExportResult(result: unknown): ExportResult | null {
  if (typeof result !== 'object' || result === null) {
    return null;
  }
  const raw = result as Record<string, unknown>;
  return typeof raw.name === 'string' && typeof raw.url === 'string'
    ? { name: raw.name, url: raw.url }
    : null;
}
