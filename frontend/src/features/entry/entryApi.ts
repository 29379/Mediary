// TanStack Query hooks for the entry page.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import {
  apiRequest,
  type EntryOut,
  type HofConflict,
  type Medium,
} from '../../shared/api/client.ts';
import { LIBRARY_KEY } from '../library/index.ts';
import { hofConflict, type HofTarget } from './hof.ts';

export function entryKey(entryId: string): readonly unknown[] {
  return ['entry', entryId];
}

export function hallOfFameKey(medium: Medium): readonly unknown[] {
  return ['hall-of-fame', medium];
}

export function useEntry(entryId: string) {
  return useQuery({
    queryKey: entryKey(entryId),
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/entries/{entry_id}', { params: { entry_id: entryId }, signal }),
  });
}

export function usePeriods() {
  return useQuery({
    queryKey: ['periods'],
    queryFn: ({ signal }) => apiRequest('get', '/api/periods', { signal }),
    staleTime: Infinity,
  });
}

export function usePlatforms() {
  return useQuery({
    queryKey: ['platforms'],
    queryFn: ({ signal }) => apiRequest('get', '/api/platforms', { signal }),
    staleTime: Infinity,
  });
}

export function useHallOfFame(medium: Medium, enabled: boolean) {
  return useQuery({
    queryKey: hallOfFameKey(medium),
    queryFn: ({ signal }) => apiRequest('get', '/api/hall-of-fame', { query: { medium }, signal }),
    enabled,
  });
}

/**
 * Entry writes (sessions, copies, WANT, PRIORITY): each returns the whole entry, which replaces
 * the cached one; the library refetches so it re-sorts.
 */
export function useEntryWrite(entryId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (task: () => Promise<EntryOut>) => task(),
    onSuccess: (entry) => {
      client.setQueryData(entryKey(entryId), entry);
    },
    onSettled: () => client.invalidateQueries({ queryKey: [...LIBRARY_KEY] }),
  });
}

/** Deletes the ENTRY, drops its cached copy, refreshes the lists it was on and goes to the library. */
export function useDeleteEntry(entry: EntryOut) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const medium = entry.work.medium;
  return useMutation({
    mutationFn: () =>
      apiRequest('delete', '/api/entries/{entry_id}', { params: { entry_id: entry.id } }),
    onSuccess: async () => {
      client.removeQueries({ queryKey: [...entryKey(entry.id)] });
      await navigate(`/library/${medium}`);
      await Promise.all(
        [LIBRARY_KEY, hallOfFameKey(medium), ['tier-lists']].map((queryKey) =>
          client.invalidateQueries({ queryKey: [...queryKey] }),
        ),
      );
    },
  });
}

export interface HofPrompt {
  readonly target: HofTarget;
  readonly conflict: HofConflict;
}

/** HALL OF FAME adds and removals; a 409 on an add becomes a `prompt` for the full / trim dialogs. */
export function useHofActions(entry: EntryOut) {
  const client = useQueryClient();
  const medium = entry.work.medium;
  const [prompt, setPrompt] = useState<HofPrompt | null>(null);

  const refresh = () =>
    Promise.all(
      [entryKey(entry.id), LIBRARY_KEY, hallOfFameKey(medium)].map((queryKey) =>
        client.invalidateQueries({ queryKey: [...queryKey] }),
      ),
    );

  const add = (target: HofTarget, replaceId: string | null = null) =>
    target.kind === 'all_time'
      ? apiRequest('post', '/api/hall-of-fame/all-time', {
          body: { entry_id: target.entryId, replace_entry_id: replaceId },
        })
      : apiRequest('post', '/api/hall-of-fame/period-favourites', {
          body: {
            session_id: target.sessionId,
            period_id: target.periodId,
            replace_session_id: replaceId,
          },
        });

  const mutation = useMutation({
    mutationFn: (task: () => Promise<unknown>) => task(),
    onSettled: refresh,
  });
  const { mutate } = mutation;

  /** A full or OVER CAP list opens the matching dialog instead of failing. */
  const addOrPrompt = async (target: HofTarget, replaceId: string | null = null) => {
    try {
      const result = await add(target, replaceId);
      setPrompt(null);
      return result;
    } catch (error) {
      const conflict = hofConflict(error);
      if (!conflict) {
        throw error;
      }
      setPrompt({ target, conflict });
      return null;
    }
  };

  const addTo = (target: HofTarget, replaceId: string | null = null) => {
    mutate(() => addOrPrompt(target, replaceId));
  };

  const remove = (target: HofTarget) => {
    mutate(() =>
      target.kind === 'all_time'
        ? apiRequest('delete', '/api/hall-of-fame/all-time/{entry_id}', {
            params: { entry_id: target.entryId },
          })
        : apiRequest('delete', '/api/hall-of-fame/period-favourites/{period_id}/{session_id}', {
            params: { period_id: target.periodId, session_id: target.sessionId },
          }),
    );
  };

  /** Trim an OVER CAP list, then try the add again. */
  const trimAndAdd = (target: HofTarget, removeIds: readonly string[]) => {
    mutate(async () => {
      if (target.kind === 'all_time') {
        await apiRequest('post', '/api/hall-of-fame/all-time/trim', {
          body: { medium, entry_ids: [...removeIds] },
        });
      } else {
        await apiRequest('post', '/api/hall-of-fame/period-favourites/{period_id}/trim', {
          params: { period_id: target.periodId },
          body: { medium, session_ids: [...removeIds] },
        });
      }
      return addOrPrompt(target);
    });
  };

  return {
    prompt,
    dismiss: () => {
      setPrompt(null);
    },
    addTo,
    remove,
    trimAndAdd,
    pending: mutation.isPending,
    error: mutation.error,
    resetError: mutation.reset,
  };
}
