// TanStack Query hooks for the library screen: VIEWS, SORT POLICIES and row edits.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';

import {
  apiRequest,
  type LibraryItem,
  type LibraryOut,
  type Medium,
  type Status,
} from '../../shared/api/client.ts';
import { LIBRARY_DATA_KEYS, LIBRARY_KEY } from '../../shared/api/queryKeys.ts';
import { applyPinOrder } from './pins.ts';

export { LIBRARY_KEY };
export const POLICIES_KEY = ['sort-policies'] as const;
export const POLICY_DEFAULTS_KEY = ['sort-policy-defaults'] as const;

/** Every MEDIUM's VIEWS list (the prefix of `viewsKey`). */
export const VIEWS_PREFIX = ['views'] as const;

export function viewsKey(medium: Medium): readonly unknown[] {
  return [...VIEWS_PREFIX, medium];
}

export function useViews(medium: Medium) {
  return useQuery({
    queryKey: viewsKey(medium),
    queryFn: ({ signal }) => apiRequest('get', '/api/views', { query: { medium }, signal }),
  });
}

export function usePolicies() {
  return useQuery({
    queryKey: POLICIES_KEY,
    queryFn: ({ signal }) => apiRequest('get', '/api/sort-policies', { signal }),
  });
}

export function usePolicyDefaults() {
  return useQuery({
    queryKey: POLICY_DEFAULTS_KEY,
    queryFn: ({ signal }) => apiRequest('get', '/api/sort-policies/defaults', { signal }),
  });
}

/**
 * Runs one write at a time and refetches what it may have changed afterwards, so the table
 * re-sorts right after a mutation. `keys` default to the library only.
 */
export function useApiTask(keys: readonly (readonly unknown[])[] = [LIBRARY_KEY]) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (task: () => Promise<unknown>) => task(),
    onSettled: () =>
      Promise.all(keys.map((queryKey) => client.invalidateQueries({ queryKey: [...queryKey] }))),
  });
}

/** The entry's latest SESSION, whose STATUS is the entry's status. */
async function latestSessionId(entryId: string): Promise<string> {
  const entry = await apiRequest('get', '/api/entries/{entry_id}', {
    params: { entry_id: entryId },
  });
  const latest = entry.sessions.reduce((a, b) => (b.sequence > a.sequence ? b : a));
  return latest.id;
}

/** Which rating an inline star cell edits. */
export type RatingField = 'quality' | 'enjoyment';

interface SessionRatings {
  readonly id: string;
  readonly sequence: number;
  readonly quality: number | null;
  readonly enjoyment: number | null;
}

/**
 * The SESSION whose ratings the library row shows (README §5: the latest rated one), else the
 * latest one. An inline rating edit writes there, so the cell changes what it shows (S13.3).
 */
export function ratedSessionId(sessions: readonly SessionRatings[]): string | undefined {
  const bySequence = [...sessions].sort((a, b) => b.sequence - a.sequence);
  const rated = bySequence.find((s) => s.quality !== null || s.enjoyment !== null);
  return (rated ?? bySequence[0])?.id;
}

export interface RowActions {
  readonly setPriority: (item: LibraryItem, priority: number | null) => void;
  readonly setStatus: (item: LibraryItem, status: Status) => void;
  readonly setRating: (item: LibraryItem, field: RatingField, stars: number | null) => void;
  readonly togglePin: (item: LibraryItem) => void;
  readonly reorderPins: (groupKey: string, ids: readonly string[]) => void;
  readonly pending: boolean;
}

/** Inline edits from the table: PRIORITY, STATUS (latest session), PINS. */
export function useRowActions() {
  const client = useQueryClient();
  // A row edit also changes the entry page, the HALL OF FAME and the dashboards (S13.11).
  const task = useApiTask(LIBRARY_DATA_KEYS);
  const { mutate } = task;

  const setPriority = useCallback(
    (item: LibraryItem, priority: number | null) => {
      mutate(() =>
        apiRequest('patch', '/api/entries/{entry_id}', {
          params: { entry_id: item.entry_id },
          body: { priority },
        }),
      );
    },
    [mutate],
  );

  const setStatus = useCallback(
    (item: LibraryItem, status: Status) => {
      mutate(async () => {
        const sessionId = await latestSessionId(item.entry_id);
        return apiRequest('patch', '/api/sessions/{session_id}', {
          params: { session_id: sessionId },
          body: { status, confirm_split: false },
        });
      });
    },
    [mutate],
  );

  const setRating = useCallback(
    (item: LibraryItem, field: RatingField, stars: number | null) => {
      mutate(async () => {
        const entry = await apiRequest('get', '/api/entries/{entry_id}', {
          params: { entry_id: item.entry_id },
        });
        const sessionId = ratedSessionId(entry.sessions);
        if (sessionId === undefined) {
          throw new Error(`${item.title} has no session`);
        }
        return apiRequest('patch', '/api/sessions/{session_id}', {
          params: { session_id: sessionId },
          body: { [field]: stars, confirm_split: false },
        });
      });
    },
    [mutate],
  );

  const togglePin = useCallback(
    (item: LibraryItem) => {
      const params = { entry_id: item.entry_id };
      mutate(() =>
        item.pin_position === null
          ? apiRequest('put', '/api/entries/{entry_id}/pin', { params })
          : apiRequest('delete', '/api/entries/{entry_id}/pin', { params }),
      );
    },
    [mutate],
  );

  const reorderPins = useCallback(
    (groupKey: string, ids: readonly string[]) => {
      // Show the new order at once; the refetch afterwards confirms it.
      client.setQueriesData<LibraryOut>({ queryKey: [...LIBRARY_KEY] }, (old) =>
        old ? applyPinOrder(old, groupKey, ids) : old,
      );
      mutate(() => apiRequest('put', '/api/pins/order', { body: { entry_ids: [...ids] } }));
    },
    [client, mutate],
  );

  const actions: RowActions = {
    setPriority,
    setStatus,
    setRating,
    togglePin,
    reorderPins,
    pending: task.isPending,
  };
  return { actions, error: task.error, reset: task.reset };
}
