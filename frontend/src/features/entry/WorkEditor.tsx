// The Details tab's WORK editors (stage 29): metadata with Edit / lock icons / Revert to
// fetched, the external-ID editor, and the Enrich / refresh button.
import { useState } from 'react';
import { Link } from 'react-router';

import type { EntryOut, WorkOut } from '../../shared/api/client.ts';
import { apiRequest } from '../../shared/api/client.ts';
import { NONE, formatNumber } from '../library/index.ts';
import { formatPreciseDate } from './dates.ts';
import { useEnrich, useIdSources, useWorkWrite } from './entryApi.ts';
import { PreciseDateInput } from './PreciseDateInput.tsx';
import {
  ID_LOCK_PREFIX,
  draftError,
  draftOf,
  enrichSummary,
  fetchedText,
  fieldLabel,
  idRows,
  idsBody,
  isLocked,
  lockedIdSources,
  takenBy,
  workFields,
  workPatch,
  type IdRow,
  type WorkDraft,
  type WorkField,
} from './workDraft.ts';

/** A label for a metadata key: `release_dates` → "Release dates". */
function keyLabel(key: string): string {
  const text = key.replace(/_/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function detailText(value: unknown): string {
  if (value === null || value === undefined || value === '') {
    return NONE;
  }
  if (Array.isArray(value)) {
    return value.map(detailText).join(', ');
  }
  if (typeof value === 'object') {
    return JSON.stringify(value);
  }
  return String(value as string | number | boolean);
}

function fieldText(work: WorkOut, field: WorkField): string {
  switch (field) {
    case 'original_title':
      return work.original_title;
    case 'polish_title':
      return work.polish_title ?? NONE;
    case 'creators':
      return work.creators.length > 0 ? work.creators.join(', ') : NONE;
    case 'release_date':
      return (
        formatPreciseDate({ date: work.release_date, precision: work.release_precision }) ??
        'Unknown'
      );
    case 'length':
      return work.length === null ? 'Unknown' : `${formatNumber(work.length)} ${work.length_unit}`;
  }
}

type Write = ReturnType<typeof useWorkWrite>;

function ErrorLine({ error }: { error: Error | string | null }) {
  if (error === null) {
    return null;
  }
  const entryId = typeof error === 'string' ? null : takenBy(error);
  return (
    <p role="alert" className="error">
      {typeof error === 'string' ? error : error.message}
      {entryId !== null && (
        <>
          {' '}
          <Link to={`/entries/${entryId}`}>Open that entry</Link>
        </>
      )}
    </p>
  );
}

function LockedValue({ work, field, write }: { work: WorkOut; field: WorkField; write: Write }) {
  const fetched = fetchedText(work, field);
  return (
    <>
      <span className="lock" role="img" aria-label="Locked: edited by hand" title="Edited by hand">
        🔒
      </span>{' '}
      <button
        type="button"
        className="link-button"
        disabled={write.isPending}
        title={`Fetched value: ${fetched}`}
        onClick={() => {
          write.mutate(() =>
            apiRequest('post', '/api/works/{work_id}/revert', {
              params: { work_id: work.id },
              body: { field },
            }),
          );
        }}
      >
        Revert to fetched ({fetched})
      </button>
    </>
  );
}

function MetadataEditForm({
  work,
  write,
  onDone,
}: {
  work: WorkOut;
  write: Write;
  onDone: () => void;
}) {
  const [draft, setDraft] = useState<WorkDraft>(() => draftOf(work));
  const invalid = draftError(draft);
  const set = (changes: Partial<WorkDraft>) => {
    setDraft((before) => ({ ...before, ...changes }));
  };
  return (
    <form
      className="work-edit"
      aria-label="Edit metadata"
      onSubmit={(event) => {
        event.preventDefault();
        const body = workPatch(work, draft);
        if (body === null) {
          onDone();
          return;
        }
        write.mutate(
          () => apiRequest('patch', '/api/works/{work_id}', { params: { work_id: work.id }, body }),
          { onSuccess: onDone },
        );
      }}
    >
      <label>
        Original title
        <input
          value={draft.originalTitle}
          onChange={(event) => {
            set({ originalTitle: event.target.value });
          }}
        />
      </label>
      <label>
        Polish title
        <input
          value={draft.polishTitle}
          onChange={(event) => {
            set({ polishTitle: event.target.value });
          }}
        />
      </label>
      {work.creator_detail !== null && (
        <label>
          {fieldLabel(work, 'creators')} (one per line)
          <textarea
            rows={2}
            value={draft.creators}
            onChange={(event) => {
              set({ creators: event.target.value });
            }}
          />
        </label>
      )}
      <PreciseDateInput
        label="Release"
        value={draft.release}
        onChange={(release) => {
          set({ release });
        }}
      />
      <label>
        Length ({work.length_unit})
        <input
          inputMode="decimal"
          value={draft.length}
          onChange={(event) => {
            set({ length: event.target.value });
          }}
        />
      </label>
      <p className="muted hint">Saved fields are locked: enrichment and imports keep them.</p>
      <ErrorLine error={invalid} />
      <div className="form-actions">
        <button type="submit" disabled={write.isPending || invalid !== null}>
          Save
        </button>
        <button type="button" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export function WorkMetadata({ entry }: { entry: EntryOut }) {
  const { work } = entry;
  const write = useWorkWrite(entry.id);
  const [editing, setEditing] = useState(false);
  return (
    <section aria-labelledby="details-metadata">
      <h2 id="details-metadata">
        Metadata{' '}
        {!editing && (
          <button
            type="button"
            onClick={() => {
              write.reset();
              setEditing(true);
            }}
          >
            Edit
          </button>
        )}
      </h2>
      {editing ? (
        <MetadataEditForm
          work={work}
          write={write}
          onDone={() => {
            setEditing(false);
          }}
        />
      ) : (
        <dl className="details-list">
          {workFields(work).map((field) => (
            <div key={field}>
              <dt>{fieldLabel(work, field)}</dt>
              <dd>
                {fieldText(work, field)}
                {isLocked(work, field) && (
                  <div>
                    <LockedValue work={work} field={field} write={write} />
                  </div>
                )}
              </dd>
            </div>
          ))}
          {Object.entries(work.details)
            .filter(([key]) => key !== work.creator_detail) // shown above, editable
            .map(([key, value]) => (
              <div key={key}>
                <dt>{keyLabel(key)}</dt>
                <dd>{detailText(value)}</dd>
              </div>
            ))}
        </dl>
      )}
      {!editing && <ErrorLine error={write.error} />}
    </section>
  );
}

function IdRowsForm({ work, write, onDone }: { work: WorkOut; write: Write; onDone: () => void }) {
  const sources = useIdSources().data ?? [];
  const [rows, setRows] = useState<IdRow[]>(() => idRows(work));
  const [nextKey, setNextKey] = useState(rows.length);
  const body = idsBody(rows);
  const options = (current: string) =>
    [...new Set([...sources, current])].filter((source) => source !== '').sort();
  const update = (key: number, changes: Partial<IdRow>) => {
    setRows((before) => before.map((row) => (row.key === key ? { ...row, ...changes } : row)));
  };
  return (
    <form
      className="id-edit"
      aria-label="Edit external IDs"
      onSubmit={(event) => {
        event.preventDefault();
        if (typeof body === 'string') {
          return;
        }
        write.mutate(
          () =>
            apiRequest('put', '/api/works/{work_id}/external-ids', {
              params: { work_id: work.id },
              body: { external_ids: body },
            }),
          { onSuccess: onDone },
        );
      }}
    >
      <ul className="link-list">
        {rows.map((row) => (
          <li key={row.key}>
            <select
              aria-label="ID source"
              value={row.source}
              onChange={(event) => {
                update(row.key, { source: event.target.value });
              }}
            >
              <option value="">Source…</option>
              {options(row.source).map((source) => (
                <option key={source} value={source}>
                  {source}
                </option>
              ))}
            </select>{' '}
            <input
              aria-label={`${row.source || 'New'} ID`}
              value={row.value}
              onChange={(event) => {
                update(row.key, { value: event.target.value });
              }}
            />{' '}
            <button
              type="button"
              className="danger"
              onClick={() => {
                setRows((before) => before.filter((other) => other.key !== row.key));
              }}
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      <button
        type="button"
        onClick={() => {
          setRows((before) => [...before, { key: nextKey, source: '', value: '' }]);
          setNextKey(nextKey + 1);
        }}
      >
        Add ID
      </button>
      <ErrorLine error={typeof body === 'string' ? body : write.error} />
      <div className="form-actions">
        <button type="submit" disabled={write.isPending || typeof body === 'string'}>
          Save IDs
        </button>
        <button type="button" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}

/** The external-ID list's edit mode and the ID locks (a source edited by hand). */
export function ExternalIdsEditor({ entry }: { entry: EntryOut }) {
  const { work } = entry;
  const write = useWorkWrite(entry.id);
  const [editing, setEditing] = useState(false);
  const locked = lockedIdSources(work);
  if (editing) {
    return (
      <IdRowsForm
        work={work}
        write={write}
        onDone={() => {
          setEditing(false);
        }}
      />
    );
  }
  return (
    <div className="id-locks">
      <button
        type="button"
        onClick={() => {
          write.reset();
          setEditing(true);
        }}
      >
        Edit IDs
      </button>
      {locked.length > 0 && (
        <p className="muted">
          <span role="img" aria-label="Locked">
            🔒
          </span>{' '}
          Edited by hand, enrichment leaves alone:{' '}
          {locked.map((source) => (
            <button
              key={source}
              type="button"
              className="link-button"
              disabled={write.isPending}
              title="Let enrichment fill this source again"
              onClick={() => {
                write.mutate(() =>
                  apiRequest('post', '/api/works/{work_id}/revert', {
                    params: { work_id: work.id },
                    body: { field: `${ID_LOCK_PREFIX}${source}` },
                  }),
                );
              }}
            >
              unlock {source}
            </button>
          ))}
        </p>
      )}
      <ErrorLine error={write.error} />
    </div>
  );
}

/** Enrich / refresh: asks every SOURCE again; locked fields stay as edited. */
export function EnrichPanel({ entry }: { entry: EntryOut }) {
  const enrich = useEnrich(entry.id);
  const percent = Math.round((enrich.job?.progress ?? 0) * 100);
  return (
    <section aria-labelledby="details-enrich">
      <h2 id="details-enrich">Sources</h2>
      <button
        type="button"
        disabled={enrich.running || entry.protected_effective}
        onClick={enrich.start}
      >
        {enrich.running ? 'Enriching…' : 'Enrich / refresh'}
      </button>
      {entry.protected_effective && (
        <p className="muted hint" role="note">
          This entry is protected. Unprotect it (Protection, above) to enrich it.
        </p>
      )}
      {enrich.running && (
        <p className="muted" role="status">
          {`${String(percent)} %`}
          {enrich.job?.message ? ` · ${enrich.job.message}` : ''}
        </p>
      )}
      {enrich.result && !enrich.running && (
        <p role="status">{enrichSummary(enrich.result.result)}</p>
      )}
      {enrich.error && <ErrorLine error={enrich.error} />}
      <p className="muted hint">
        Asks every source again (by ID, else by title) and fetches a cover if there is none. Fields
        you edited keep your value.
      </p>
    </section>
  );
}
