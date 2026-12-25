// Bulk cover re-fetch from the table: one job for the selected entries.
import { useQueryClient } from '@tanstack/react-query';

import { apiRequest, type JobOut } from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import { LIBRARY_KEY } from './libraryApi.ts';

export type RefetchStatus = 'fetched' | 'exhausted' | 'failed' | 'protected';

export interface RefetchOutcome {
  readonly entryId: string;
  readonly status: RefetchStatus;
  readonly message: string | null;
}

export interface RefetchSummary {
  readonly counts: Record<RefetchStatus, number>;
  readonly entries: readonly RefetchOutcome[];
}

const STATUSES: readonly RefetchStatus[] = ['fetched', 'exhausted', 'failed', 'protected'];

function asStatus(value: unknown): RefetchStatus {
  return STATUSES.find((status) => status === value) ?? 'failed';
}

/** Reads the bulk job's result: `{fetched, exhausted, failed, entries: [{entry_id, status, message}]}`. */
export function refetchSummary(job: JobOut): RefetchSummary {
  const result = job.result ?? {};
  const raw = Array.isArray(result.entries) ? (result.entries as unknown[]) : [];
  const entries = raw.map((value): RefetchOutcome => {
    const entry = (value ?? {}) as Record<string, unknown>;
    return {
      entryId: String(entry.entry_id),
      status: asStatus(entry.status),
      message: typeof entry.message === 'string' ? entry.message : null,
    };
  });
  const counts = { fetched: 0, exhausted: 0, failed: 0, protected: 0 };
  for (const entry of entries) {
    counts[entry.status] += 1;
  }
  return { counts, entries };
}

export function summaryLine(summary: RefetchSummary): string {
  return STATUSES.filter((status) => status !== 'protected' || summary.counts[status] > 0)
    .map((status) => `${String(summary.counts[status])} ${status}`)
    .join(', ');
}

/** Starts the job and polls it; the library refetches when it ends. */
export function useBulkRefetch() {
  const client = useQueryClient();
  const task = useJobTask(() => client.invalidateQueries({ queryKey: [...LIBRARY_KEY] }));
  return {
    start: (entryIds: readonly string[]) => {
      task.run(() =>
        apiRequest('post', '/api/covers/bulk-refetch', { body: { entry_ids: [...entryIds] } }),
      );
    },
    job: task.job,
    summary: task.result ? refetchSummary(task.result) : null,
    running: task.running,
    error: task.error,
    dismiss: task.reset,
  };
}
