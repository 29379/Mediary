import { useState } from 'react';
import { Link } from 'react-router';

import type { PeriodOut, TidySession } from '../../shared/api/client.ts';
import { HalfStarInput } from '../entry/index.ts';
import { STATUS_LABELS, mediumLabel } from '../library/index.ts';
import { usePeriods, useSaveSession, useTidySessions } from './reviewApi.ts';
import type { MediumFilter } from './reviewInfo.ts';
import { startDraft, tidyBody, tidyOfMedium } from './tidyInfo.ts';

function TidyRow({ row, periods }: { row: TidySession; periods: readonly PeriodOut[] }) {
  const [draft, setDraft] = useState(() => startDraft(row));
  const save = useSaveSession();
  const body = tidyBody(row, draft);
  const year = row.release_year === null ? '' : ` (${String(row.release_year)})`;
  return (
    <li className="tidy-row" aria-label={row.title}>
      <span className="tidy-title">
        <Link to={`/entries/${row.entry_id}`}>
          {row.title}
          {year}
        </Link>
        <span className="muted">
          {mediumLabel(row.medium)} · {STATUS_LABELS[row.status]}
        </span>
      </span>
      {row.needs_period && (
        <select
          aria-label={`Period of ${row.title}`}
          value={draft.periodId ?? ''}
          onChange={(event) => {
            setDraft({ ...draft, periodId: event.target.value || null });
          }}
        >
          <option value="">No period</option>
          {periods.map((period) => (
            <option key={period.id} value={period.id}>
              {period.name}
            </option>
          ))}
        </select>
      )}
      {row.unsplit && (
        <span className="tidy-ratings">
          <HalfStarInput
            label={`Quality of ${row.title}`}
            value={draft.quality}
            onChange={(quality) => {
              setDraft({ ...draft, quality });
            }}
          />
          <HalfStarInput
            label={`Enjoyment of ${row.title}`}
            value={draft.enjoyment}
            onChange={(enjoyment) => {
              setDraft({ ...draft, enjoyment });
            }}
          />
        </span>
      )}
      <button
        type="button"
        className="primary"
        disabled={body === null || save.isPending}
        onClick={() => {
          if (body !== null) {
            save.mutate({ sessionId: row.session_id, body });
          }
        }}
      >
        Save
      </button>
      {save.error && (
        <span role="alert" className="error">
          {save.error.message}
        </span>
      )}
    </li>
  );
}

/**
 * Finished / dropped sessions with no PERIOD, and sessions with UNSPLIT ratings, of every
 * MEDIUM: pick the PERIOD, set the two ratings, Save. A row leaves once it is tidy.
 */
export function TidySessions({ filter }: { filter: MediumFilter }) {
  const rows = useTidySessions();
  const periods = usePeriods();
  const shown = rows.data ? tidyOfMedium(rows.data, filter) : undefined;
  return (
    <section className="tidy-sessions" aria-label="Sessions to tidy">
      <h2>Sessions to tidy</h2>
      <p className="muted hint">
        Finished or dropped with no period, or with an imported score not split yet. Save keeps the
        stars shown as the separate quality and enjoyment.
      </p>
      {rows.isError && (
        <p role="alert" className="error">
          Couldn't load the sessions: {rows.error.message}
        </p>
      )}
      {shown?.length === 0 && <p className="muted">Every session is tidy.</p>}
      {shown && shown.length > 0 && (
        <>
          <p className="muted">{`${String(shown.length)} sessions to tidy`}</p>
          <ul className="tidy-list">
            {shown.map((row) => (
              <TidyRow key={row.session_id} row={row} periods={periods.data ?? []} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
