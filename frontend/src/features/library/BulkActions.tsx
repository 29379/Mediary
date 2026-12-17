import { Link } from 'react-router';

import type { LibraryItem } from '../../shared/api/client.ts';
import { summaryLine, type useBulkRefetch } from './bulkRefetch.ts';

type BulkRefetch = ReturnType<typeof useBulkRefetch>;

/** "N selected · Re-fetch covers · Select all · Clear" above the table. */
export function BulkBar({
  count,
  total,
  busy,
  onRefetch,
  onSelectAll,
  onClear,
}: {
  count: number;
  total: number;
  busy: boolean;
  onRefetch: () => void;
  onSelectAll: () => void;
  onClear: () => void;
}) {
  return (
    <div className="bulk-bar" role="toolbar" aria-label="Selected rows">
      <span className="muted">{count} selected</span>
      <button type="button" disabled={count === 0 || busy} onClick={onRefetch}>
        Re-fetch covers
      </button>
      {count < total && (
        <button type="button" onClick={onSelectAll}>
          Select all
        </button>
      )}
      {count > 0 && (
        <button type="button" onClick={onClear}>
          Clear
        </button>
      )}
      <Link to="/covers/to-check">Covers to check</Link>
    </div>
  );
}

/** Job progress toast; when done, the counts and every entry that got no new cover. */
export function RefetchToast({
  refetch,
  titleOf,
}: {
  refetch: BulkRefetch;
  titleOf: (entryId: string) => LibraryItem['title'];
}) {
  const { running, job, summary, error } = refetch;
  if (!running && !summary && !error) {
    return null;
  }
  const unchanged = summary?.entries.filter((entry) => entry.status !== 'fetched') ?? [];
  return (
    <div className="toast" role="status">
      {running && (
        <p>
          Re-fetching covers… {String(Math.round((job?.progress ?? 0) * 100))} %
          {job?.message ? ` · ${job.message}` : ''}
        </p>
      )}
      {summary && (
        <>
          <p>Covers re-fetched: {summaryLine(summary)}.</p>
          {unchanged.length > 0 && (
            <ul>
              {unchanged.map((entry) => (
                <li key={entry.entryId}>
                  {titleOf(entry.entryId)}: {entry.message ?? entry.status}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {error && <p className="error">Re-fetch failed: {error.message}</p>}
      {!running && (
        <button type="button" onClick={refetch.dismiss}>
          Dismiss
        </button>
      )}
    </div>
  );
}
