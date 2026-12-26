import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  apiGet,
  apiRequest,
  type Medium,
  type Resolution,
  type SessionIn,
} from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import {
  IMPORT_REVIEW_KEY,
  LIBRARY_DATA_KEYS,
  refreshLibraryData,
  TIDY_SESSIONS_KEY,
} from '../../shared/api/queryKeys.ts';
import { useOfferTrims } from '../entry/overCapTrims.ts';

export const REVIEW_KEY = IMPORT_REVIEW_KEY;

/** The open IMPORT REVIEW items, oldest first. */
export function useReviewItems() {
  return useQuery({
    queryKey: [...REVIEW_KEY],
    queryFn: ({ signal }) => apiGet('/api/import-review', {}, signal),
  });
}

/** Record a decision; the item leaves the open list. */
export function useResolve() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, body }: { itemId: string; body: Resolution }) =>
      apiRequest('post', '/api/import-review/{item_id}/resolve', {
        params: { item_id: itemId },
        body,
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: [...REVIEW_KEY] }),
  });
}

/** Finished / dropped sessions with no PERIOD, and sessions with UNSPLIT ratings. */
export function useTidySessions() {
  return useQuery({
    queryKey: [...TIDY_SESSIONS_KEY],
    queryFn: ({ signal }) => apiRequest('get', '/api/import-review/sessions', { signal }),
  });
}

export function usePeriods() {
  return useQuery({
    queryKey: ['periods'],
    queryFn: ({ signal }) => apiRequest('get', '/api/periods', { signal }),
    staleTime: Infinity,
  });
}

/** Save one tidied session; the library, the dashboards and this list follow. A ❤️ list the
 * new PERIOD left over its cap is offered for trimming (ADR-0027). */
export function useSaveSession() {
  const client = useQueryClient();
  const offerTrims = useOfferTrims();
  return useMutation({
    mutationFn: ({ sessionId, body }: { sessionId: string; body: SessionIn }) =>
      apiRequest('patch', '/api/sessions/{session_id}', {
        params: { session_id: sessionId },
        body,
      }),
    onSuccess: (updated) => {
      offerTrims(updated.work.medium, updated.over_cap_periods);
      return refreshLibraryData(client);
    },
    // A row whose session is gone (the entry was deleted elsewhere) leaves on the refetch.
    onError: () => client.invalidateQueries({ queryKey: [...TIDY_SESSIONS_KEY] }),
  });
}

/** Run a MEDIUM's enrichment now, which applies the decisions made here (a job). */
export function useEnrichmentRun() {
  const client = useQueryClient();
  const task = useJobTask(() => refreshLibraryData(client, [...LIBRARY_DATA_KEYS, REVIEW_KEY]));
  return {
    ...task,
    start: (medium: Medium) => {
      task.run(() => apiRequest('post', '/api/imports/enrichment', { body: { medium } }));
    },
  };
}

/** "updated 3, skipped 1 · matched from review 2": a finished enrichment job's summary. */
export function enrichmentSummary(result: unknown): string | null {
  if (typeof result !== 'object' || result === null) {
    return null;
  }
  const report = result as { updated?: unknown; skipped?: unknown; counts?: unknown };
  const parts: string[] = [];
  if (typeof report.updated === 'number' && typeof report.skipped === 'number') {
    parts.push(`updated ${String(report.updated)}, skipped ${String(report.skipped)}`);
  }
  if (typeof report.counts === 'object' && report.counts !== null) {
    const counts = Object.entries(report.counts as Record<string, unknown>)
      .filter((entry): entry is [string, number] => typeof entry[1] === 'number')
      .map(([name, count]) => `${name} ${String(count)}`);
    if (counts.length > 0) {
      parts.push(counts.join(', '));
    }
  }
  return parts.length > 0 ? parts.join(' · ') : null;
}
