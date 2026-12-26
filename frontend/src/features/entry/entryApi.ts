// TanStack Query hooks for the entry page.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import {
  apiRequest,
  type EntryOut,
  type HofConflict,
  type Medium,
  type OverCapPeriod,
} from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import {
  COVERS_KEY,
  DASHBOARDS_KEY,
  ENTRY_KEY,
  HALL_OF_FAME_KEY,
  IMPORT_REVIEW_KEY,
  LIBRARY_DATA_KEYS,
  LIBRARY_KEY,
  PLATFORMS_KEY,
  TIDY_SESSIONS_KEY,
  WANTED_KEY,
  refreshLibraryData,
} from '../../shared/api/queryKeys.ts';
import { hofConflict, type HofTarget } from './hof.ts';
import { useOfferTrims } from './overCapTrims.ts';

export function entryKey(entryId: string): readonly unknown[] {
  return [ENTRY_KEY, entryId];
}

export function hallOfFameKey(medium: Medium): readonly unknown[] {
  return [HALL_OF_FAME_KEY, medium];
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
    queryKey: [...PLATFORMS_KEY],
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
 * Entry writes (sessions, copies, want lines, PRIORITY): each returns the whole entry, which
 * replaces the cached one; the library refetches so it re-sorts, and the HALL OF FAME,
 * dashboards and the Wanted page follow (a status or date change moves a session between their
 * lists); the PLATFORMS list refetches for its usage counts.
 */
export function useEntryWrite(entryId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (task: () => Promise<EntryOut>) => task(),
    onSuccess: (entry) => {
      client.setQueryData(entryKey(entryId), entry);
    },
    onSettled: () =>
      refreshLibraryData(client, [
        LIBRARY_KEY,
        [HALL_OF_FAME_KEY],
        [DASHBOARDS_KEY],
        TIDY_SESSIONS_KEY,
        [WANTED_KEY],
        PLATFORMS_KEY,
      ]),
  });
}

/** Deletes the ENTRY, drops its cached copy, refreshes the lists it was on and goes to the library. */
export function useDeleteEntry(entry: EntryOut) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const offerTrims = useOfferTrims();
  const medium = entry.work.medium;
  return useMutation({
    mutationFn: () =>
      apiRequest('delete', '/api/entries/{entry_id}', { params: { entry_id: entry.id } }),
    onSuccess: async (result) => {
      // A ❤️ list the delete left over its cap: the trim stays open in the library (stage 51).
      offerTrims(medium, result.over_cap_periods);
      client.removeQueries({ queryKey: [...entryKey(entry.id)] });
      await navigate(`/library/${medium}`);
      await refreshLibraryData(client, [
        LIBRARY_KEY,
        hallOfFameKey(medium),
        [DASHBOARDS_KEY],
        TIDY_SESSIONS_KEY,
        ['tier-lists'],
      ]);
    },
  });
}

/** Merges this ENTRY (a duplicate) into another, then opens the kept one (K.10). */
export function useMergeEntry(entry: EntryOut) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const offerTrims = useOfferTrims();
  return useMutation({
    mutationFn: (targetId: string) =>
      apiRequest('post', '/api/entries/{entry_id}/merge', {
        params: { entry_id: entry.id },
        body: { target_entry_id: targetId },
      }),
    onSuccess: async (result) => {
      offerTrims(result.entry.work.medium, result.over_cap_periods); // stage 51
      client.removeQueries({ queryKey: [...entryKey(entry.id)] });
      client.setQueryData(entryKey(result.entry.id), result.entry);
      await navigate(`/entries/${result.entry.id}`);
      await refreshLibraryData(client, [
        LIBRARY_KEY,
        [HALL_OF_FAME_KEY],
        [DASHBOARDS_KEY],
        TIDY_SESSIONS_KEY,
        ['tier-lists'],
        ['side-datasets'],
      ]);
    },
  });
}

export interface HofPrompt {
  readonly target: HofTarget;
  readonly conflict: HofConflict;
  /** A session edit left the list over its cap (stage 49): trim only, nothing is added after. */
  readonly trimOnly?: boolean;
  readonly periodName?: string;
}

/** Remove-only trim prompts for the PERIODS a session edit left over their cap (ADR-0025). */
export function trimPrompts(
  sessionId: string,
  periods: readonly OverCapPeriod[],
): readonly HofPrompt[] {
  return periods.map((period) => ({
    target: { kind: 'period', sessionId, periodId: period.period_id },
    conflict: period,
    trimOnly: true,
    periodName: period.period_name,
  }));
}

/** HALL OF FAME adds and removals; a 409 on an add becomes a `prompt` for the full / trim dialogs. */
export function useHofActions(entry: EntryOut) {
  const client = useQueryClient();
  const medium = entry.work.medium;
  // Open dialogs, first shown first: one 409 prompt, or the trims a session edit asked for.
  const [queue, setQueue] = useState<readonly HofPrompt[]>([]);
  const prompt = queue[0] ?? null;
  const setPrompt = (next: HofPrompt | null) => {
    setQueue(next ? [next] : []);
  };
  const next = () => {
    setQueue((old) => old.slice(1));
  };

  // The dashboards' 🏆 / ❤️ widgets follow at once (round-2 note on stages 11–12).
  const refresh = () => refreshLibraryData(client, LIBRARY_DATA_KEYS);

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

  /** Trim an OVER CAP list, then try the add again (a trim-only prompt just closes). */
  const trimAndAdd = (current: HofPrompt, removeIds: readonly string[]) => {
    const { target } = current;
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
      if (current.trimOnly) {
        next();
        return null;
      }
      return addOrPrompt(target);
    });
  };

  return {
    prompt,
    dismiss: next,
    /** Opens a remove-only trim for each PERIOD a session edit left over its cap. */
    offerTrims: (sessionId: string, periods: readonly OverCapPeriod[]) => {
      if (periods.length > 0) {
        setQueue(trimPrompts(sessionId, periods));
      }
    },
    addTo,
    remove,
    trimAndAdd,
    pending: mutation.isPending,
    error: mutation.error,
    resetError: mutation.reset,
  };
}

/** The SOURCES an external ID can be typed for (each has an ID pattern on the server). */
export function useIdSources() {
  return useQuery({
    queryKey: ['works', 'id-sources'],
    queryFn: ({ signal }) => apiRequest('get', '/api/works/id-sources', { signal }),
    staleTime: Infinity,
  });
}

/**
 * WORK edits (title, Polish title, release, LENGTH, external IDs, Revert to fetched, stage 29):
 * the returned entry replaces the cached one; the library, HALL OF FAME, dashboards and IMPORT
 * REVIEW follow (titles, years and LENGTH show and sort there).
 */
export function useWorkWrite(entryId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (task: () => Promise<EntryOut>) => task(),
    onSuccess: (entry) => {
      client.setQueryData(entryKey(entryId), entry);
    },
    onSettled: () =>
      refreshLibraryData(client, [
        LIBRARY_KEY,
        [HALL_OF_FAME_KEY],
        [DASHBOARDS_KEY],
        TIDY_SESSIONS_KEY,
        IMPORT_REVIEW_KEY,
      ]),
  });
}

/** Enrich / refresh: a job asks every SOURCE again; when it ends, every view of the entry follows. */
export function useEnrich(entryId: string) {
  const client = useQueryClient();
  const task = useJobTask(() =>
    refreshLibraryData(client, [
      entryKey(entryId),
      LIBRARY_KEY,
      [HALL_OF_FAME_KEY],
      [DASHBOARDS_KEY],
      IMPORT_REVIEW_KEY,
      TIDY_SESSIONS_KEY,
      [COVERS_KEY],
    ]),
  );
  return {
    ...task,
    start: () => {
      task.run(() =>
        apiRequest('post', '/api/entries/{entry_id}/enrich', { params: { entry_id: entryId } }),
      );
    },
  };
}
