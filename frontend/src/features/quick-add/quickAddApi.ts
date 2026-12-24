import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import {
  apiGet,
  apiRequest,
  type JobOut,
  type Medium,
  type QuickAddIn,
} from '../../shared/api/client.ts';
import { JobFailedError, waitForJob } from '../../shared/api/jobs.ts';
import {
  DASHBOARDS_KEY,
  ENTRY_KEY,
  LIBRARY_KEY,
  TIDY_SESSIONS_KEY,
  refreshLibraryData,
} from '../../shared/api/queryKeys.ts';

export const MIN_QUERY = 2;
export const SEARCH_DEBOUNCE_MS = 350;

export function searchKey(medium: Medium, query: string): readonly unknown[] {
  return ['search', medium, query];
}

/** The SOURCES' hits for a query, merged per WORK (cached: the sources are slow). */
export function useSearch(medium: Medium, query: string) {
  const q = query.trim();
  return useQuery({
    queryKey: searchKey(medium, q),
    queryFn: ({ signal }) => apiGet('/api/search', { medium, q }, signal),
    enabled: q.length >= MIN_QUERY,
    staleTime: 10 * 60 * 1000,
    retry: false,
  });
}

/** Create the entry; the library refetches so it shows up at once. */
export function useQuickAdd() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: QuickAddIn) => apiRequest('post', '/api/quick-add', { body }),
    onSuccess: () => refreshLibraryData(client),
  });
}

export interface FollowUp {
  readonly job: JobOut | null;
  readonly done: boolean;
  readonly error: string | null;
}

/**
 * Follows the background job (metadata, then the cover) of a quick-added entry. When it ends,
 * the library and the entry refetch with what arrived. Polling stops on unmount.
 */
export function useFollowUp(jobId: string, entryId: string): FollowUp {
  const client = useQueryClient();
  const [state, setState] = useState<FollowUp>({ job: null, done: false, error: null });
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () =>
      refreshLibraryData(client, [
        LIBRARY_KEY,
        [ENTRY_KEY, entryId],
        [DASHBOARDS_KEY],
        TIDY_SESSIONS_KEY,
      ]);
    waitForJob(jobId, {
      signal: controller.signal,
      onUpdate: (job) => {
        setState((before) => ({ ...before, job }));
      },
    }).then(
      (job) => {
        setState({ job, done: true, error: null });
        return refresh();
      },
      (error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        const job = error instanceof JobFailedError ? error.job : null;
        const message = error instanceof Error ? error.message : String(error);
        setState({ job, done: true, error: message });
      },
    );
    return () => {
      controller.abort();
    };
  }, [client, jobId, entryId]);
  return state;
}

/** The cover outcome a finished quick-add job reports, e.g. "new cover from steam (header)". */
export function coverMessage(job: JobOut | null): string | null {
  const cover = (job?.result as { cover?: { message?: unknown } } | null | undefined)?.cover;
  return typeof cover?.message === 'string' ? cover.message : null;
}
