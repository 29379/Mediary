import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiGet, apiRequest, type Resolution } from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import { LIBRARY_KEY } from '../library/index.ts';

export const REVIEW_KEY = ['import-review'] as const;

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

/** Run the game enrichment now, which applies the decisions made here (a job). */
export function useEnrichmentRun() {
  const client = useQueryClient();
  const task = useJobTask(() =>
    Promise.all([
      client.invalidateQueries({ queryKey: [...REVIEW_KEY] }),
      client.invalidateQueries({ queryKey: [...LIBRARY_KEY] }),
    ]),
  );
  return {
    ...task,
    start: () => {
      task.run(() => apiRequest('post', '/api/imports/enrichment', { body: {} }));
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
