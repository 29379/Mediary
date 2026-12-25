// Settings → Protection (stage 48, ADR-0023): the "protect new entries" default per MEDIUM, and
// "Deleted by you", the entries the owner deleted, which no import re-creates until restored.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  apiGet,
  apiRequest,
  type DeletedEntry,
  type Preferences,
} from '../../shared/api/client.ts';
import { DELETED_ENTRIES_KEY } from '../../shared/api/queryKeys.ts';
import { ENABLED_MEDIA, mediumLabel } from '../library/index.ts';

function useDeletedEntries() {
  return useQuery({
    queryKey: [...DELETED_ENTRIES_KEY],
    queryFn: ({ signal }) => apiGet('/api/deleted-entries', undefined, signal),
  });
}

function useRestore() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiRequest('post', '/api/deleted-entries/{record_id}/restore', {
        params: { record_id: id },
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: [...DELETED_ENTRIES_KEY] }),
  });
}

/** "2026-12-25T21:04:00" → "25/12/2026". */
function deletedOn(at: string): string {
  const [year, month, day] = at.slice(0, 10).split('-');
  return `${day ?? ''}/${month ?? ''}/${year ?? ''}`;
}

function DeletedRow({ entry }: { entry: DeletedEntry }) {
  const restore = useRestore();
  return (
    <li>
      <span>
        {entry.title}
        {entry.year !== null && <span className="muted"> ({entry.year})</span>}
        <span className="muted">
          {' '}
          · {mediumLabel(entry.medium)} · deleted {deletedOn(entry.deleted_at)}
        </span>
      </span>{' '}
      <button
        type="button"
        disabled={restore.isPending}
        onClick={() => {
          restore.mutate(entry.id);
        }}
      >
        Restore
      </button>
      {restore.error && (
        <span role="alert" className="error">
          {' '}
          {restore.error.message}
        </span>
      )}
    </li>
  );
}

export function ProtectionSettings({
  settings,
  pending,
  onSave,
}: {
  settings: Preferences;
  pending: boolean;
  onSave: (body: Preferences) => void;
}) {
  const deleted = useDeletedEntries();
  const defaults = settings.protected_by_default;
  return (
    <section aria-labelledby="settings-protection">
      <h2 id="settings-protection">Protection</h2>
      <p className="muted hint">
        A protected entry is never changed by enrichment, the TMDB refresh, an import or a bulk
        cover job. Entries that existed on 25/12/2026 are protected; an entry&apos;s own switch (on
        its page) wins over these defaults, which apply to entries without one.
      </p>
      <ul className="protection-defaults">
        {ENABLED_MEDIA.map((medium) => (
          <li key={medium}>
            <label>
              <input
                type="checkbox"
                checked={defaults[medium] ?? false}
                disabled={pending}
                onChange={(event) => {
                  onSave({
                    ...settings,
                    protected_by_default: { ...defaults, [medium]: event.target.checked },
                  });
                }}
              />{' '}
              Protect new {mediumLabel(medium).toLowerCase()} entries
            </label>
          </li>
        ))}
      </ul>
      <h3 id="settings-deleted">Deleted by you</h3>
      <p className="muted hint">
        No import brings these back. Restore lets the next run of its import add the entry again.
      </p>
      {deleted.isError && (
        <p role="alert" className="error">
          {deleted.error.message}
        </p>
      )}
      {deleted.data?.length === 0 && <p className="muted">Nothing deleted.</p>}
      {deleted.data && deleted.data.length > 0 && (
        <ul className="deleted-entries" aria-labelledby="settings-deleted">
          {deleted.data.map((entry) => (
            <DeletedRow key={entry.id} entry={entry} />
          ))}
        </ul>
      )}
    </section>
  );
}
