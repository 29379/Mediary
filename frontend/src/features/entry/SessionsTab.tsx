import { useState } from 'react';

import type {
  EntryOut,
  PeriodListOut,
  PeriodOut,
  PlatformOut,
  SessionIn,
  SessionOut,
  Status,
} from '../../shared/api/client.ts';
import { REPLAY_NOUN, STATUS_LABELS, formatNumber } from '../library/index.ts';
import { formatPreciseDate } from './dates.ts';
import { HalfStarInput, StarsDisplay } from './HalfStarInput.tsx';
import { slotsTitle } from '../settings/hofCaps.ts';
import type { HofTarget } from './hof.ts';
import { PreciseDateInput } from './PreciseDateInput.tsx';
import {
  datesInOrder,
  draftFromSession,
  isDated,
  newestFirst,
  sessionPatch,
  type SessionDraft,
} from './sessionDraft.ts';

export interface SessionActions {
  /** Saves the edit; `onDone` runs once the server has answered, with its error if refused,
   * so the editor closes only on success and keeps the draft otherwise (stage 51). */
  readonly update: (
    session: SessionOut,
    body: SessionIn,
    onDone?: (error: Error | null) => void,
  ) => void;
  readonly confirmSplit: (session: SessionOut) => void;
  readonly add: () => void;
  readonly remove: (session: SessionOut) => void;
  readonly toggleFavourite: (target: HofTarget, isFavourite: boolean) => void;
  /** A PERIOD's ❤️ list with its cap (stage 45), once the HALL OF FAME has loaded. */
  readonly slots?: (periodId: string) => PeriodSlots | null;
  readonly pending: boolean;
}

export type PeriodSlots = Pick<PeriodListOut, 'items' | 'cap' | 'n' | 'over_cap'>;

/** "❤️ 3 / 4" next to the toggle; red when OVER CAP; hover: "16 played → 4 slots". */
function SlotCount({ slots }: { slots: PeriodSlots }) {
  return (
    <span
      className={slots.over_cap ? 'hof-slots over-cap' : 'hof-slots muted'}
      title={slotsTitle(slots.n, slots.cap)}
    >
      ❤️ {slots.items.length} / {slots.cap}
      {slots.over_cap && ' · over cap'}
    </span>
  );
}

const STATUSES = Object.keys(STATUS_LABELS) as Status[];

function dateRange(session: SessionOut): string | null {
  const start = formatPreciseDate({ date: session.start_date, precision: session.start_precision });
  const finish = formatPreciseDate({
    date: session.finish_date,
    precision: session.finish_precision,
  });
  if (start && finish) {
    return start === finish ? finish : `${start} → ${finish}`;
  }
  if (start) {
    return `Started ${start}`;
  }
  return finish ? `Finished ${finish}` : null;
}

function ImportedScores({ session }: { session: SessionOut }) {
  if (session.imported_scores.length === 0) {
    return null;
  }
  return (
    <span className="muted">
      Imported:{' '}
      {session.imported_scores
        .map(
          (score) =>
            `${formatNumber(score.value)} / ${formatNumber(score.scale_max)} (${score.source})`,
        )
        .join(', ')}
    </span>
  );
}

/** "12 / 24 episodes" (PROGRESS out of the WORK's parts), else "3.5 hours". */
function progressText(progress: number, unit: string, total: number | null): string {
  const of = total === null ? '' : ` / ${String(total)}`;
  return `${formatNumber(progress)}${of} ${unit}`;
}

function SessionEditor({
  session,
  unit,
  total,
  periods,
  platforms,
  actions,
  onClose,
}: {
  session: SessionOut;
  unit: string;
  /** PROGRESS counts parts out of this many (TV episodes); null = in the LENGTH unit. */
  total: number | null;
  periods: readonly PeriodOut[];
  platforms: readonly PlatformOut[];
  actions: SessionActions;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<SessionDraft>(() => draftFromSession(session));
  const dated = isDated(draft);
  const backlog = draft.status === 'backlog';
  const set = (changes: Partial<SessionDraft>) => {
    setDraft((old) => ({ ...old, ...changes }));
  };
  const [problem, setProblem] = useState<string | null>(null);
  const save = () => {
    if (!datesInOrder(draft)) {
      setProblem('The finish date is before the start date.');
      return;
    }
    const body = sessionPatch(session, draft);
    if (!body) {
      onClose();
      return;
    }
    setProblem(null);
    actions.update(session, body, (error) => {
      if (error) {
        setProblem(error.message); // the draft stays, nothing typed is lost
      } else {
        onClose();
      }
    });
  };
  return (
    <form
      className="session-editor"
      aria-label="Edit session"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <label>
        Status
        <select
          value={draft.status}
          onChange={(event) => {
            set({ status: event.target.value as Status });
          }}
        >
          {STATUSES.map((status) => (
            <option key={status} value={status}>
              {STATUS_LABELS[status]}
            </option>
          ))}
        </select>
      </label>
      <div className="session-dates">
        <PreciseDateInput
          label="Start"
          value={draft.start}
          onChange={(start) => {
            set({ start });
          }}
        />
        <PreciseDateInput
          label="Finish"
          value={draft.finish}
          onChange={(finish) => {
            set({ finish });
          }}
        />
      </div>
      <label>
        Period
        <select
          value={backlog ? '' : (draft.periodId ?? '')}
          disabled={dated || backlog}
          title={
            backlog
              ? 'A Backlog session has no period'
              : dated
                ? 'The period follows the dates'
                : undefined
          }
          onChange={(event) => {
            set({ periodId: event.target.value || null });
          }}
        >
          <option value="">No period</option>
          {periods.map((period) => (
            <option key={period.id} value={period.id}>
              {period.name}
            </option>
          ))}
        </select>
      </label>
      <p className="muted hint">
        {backlog
          ? 'A Backlog session has no period: it gets one once it is played.'
          : dated
            ? 'The period follows the dates (set on save). Clear both dates to pick one by hand.'
            : 'Without dates, pick the period by hand. A start or finish date sets it for you.'}
      </p>
      <label>
        Platform
        <select
          value={draft.platformId ?? ''}
          onChange={(event) => {
            set({ platformId: event.target.value || null });
          }}
        >
          <option value="">None</option>
          {platforms.map((platform) => (
            <option key={platform.id} value={platform.id}>
              {platform.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Progress ({unit})
        <input
          type="number"
          min={0}
          max={total ?? undefined}
          step={total === null ? 'any' : 1}
          inputMode={total === null ? 'decimal' : 'numeric'}
          value={draft.progress}
          onChange={(event) => {
            set({ progress: event.target.value });
          }}
        />
        {total !== null && <span className="muted"> / {total}</span>}
      </label>
      <div className="session-ratings">
        <div className="rating-field">
          <span>Quality</span>
          <HalfStarInput
            label="Quality"
            value={draft.quality}
            onChange={(quality) => {
              set({ quality });
            }}
          />
        </div>
        <div className="rating-field">
          <span>Enjoyment</span>
          <HalfStarInput
            label="Enjoyment"
            value={draft.enjoyment}
            onChange={(enjoyment) => {
              set({ enjoyment });
            }}
          />
        </div>
      </div>
      <label className="note-field">
        Thoughts note <span className="muted">(private)</span>
        <textarea
          rows={6}
          value={draft.note}
          onChange={(event) => {
            set({ note: event.target.value });
          }}
        />
      </label>
      {problem && (
        <p role="alert" className="error">
          {problem}
        </p>
      )}
      <div className="form-actions">
        <button type="submit" className="primary" disabled={actions.pending}>
          Save
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function SessionCard({
  session,
  unit,
  total,
  number,
  canDelete,
  periods,
  platforms,
  actions,
}: {
  session: SessionOut;
  unit: string;
  total: number | null;
  number: number;
  canDelete: boolean;
  periods: readonly PeriodOut[];
  platforms: readonly PlatformOut[];
  actions: SessionActions;
}) {
  const [editing, setEditing] = useState(false);
  const range = dateRange(session);
  const periodId = session.period_id;
  const isFavourite = periodId !== null && session.favourite_in.includes(periodId);
  const notPlayed = session.status === 'backlog';
  const slots = periodId === null ? null : (actions.slots?.(periodId) ?? null);
  return (
    <li className="session-card" aria-label={`Session ${String(number)}`}>
      <div className="session-head">
        <strong>Session {number}</strong>
        <span className={`status status-${session.status}`}>{STATUS_LABELS[session.status]}</span>
        {range && <span>{range}</span>}
        {session.period_name && <span className="muted">{session.period_name}</span>}
        {session.platform_name && <span className="muted">{session.platform_name}</span>}
        {session.progress !== null && (
          <span className="muted">Progress {progressText(session.progress, unit, total)}</span>
        )}
      </div>
      {editing ? (
        <SessionEditor
          session={session}
          unit={unit}
          total={total}
          periods={periods}
          platforms={platforms}
          actions={actions}
          onClose={() => {
            setEditing(false);
          }}
        />
      ) : (
        <>
          <div className="session-ratings">
            <span className="rating-field">
              Quality <StarsDisplay label="Quality" value={session.quality} />
            </span>
            <span className="rating-field">
              Enjoyment <StarsDisplay label="Enjoyment" value={session.enjoyment} />
            </span>
          </div>
          {session.unsplit && (
            <div className="unsplit-note">
              <span>
                Imported score, not split into quality and enjoyment yet.{' '}
                <ImportedScores session={session} />
              </span>
              <button
                type="button"
                disabled={actions.pending}
                onClick={() => {
                  actions.confirmSplit(session);
                }}
              >
                Confirm split
              </button>
            </div>
          )}
          {!session.unsplit && <ImportedScores session={session} />}
          {session.note && <p className="session-note">{session.note}</p>}
          <div className="form-actions">
            <button
              type="button"
              onClick={() => {
                setEditing(true);
              }}
            >
              Edit
            </button>
            <button
              type="button"
              aria-pressed={isFavourite}
              disabled={periodId === null || actions.pending || (notPlayed && !isFavourite)}
              title={
                periodId === null
                  ? 'Set a period first'
                  : notPlayed && !isFavourite
                    ? 'Only a played session (not Backlog) can be a period favourite'
                    : undefined
              }
              onClick={() => {
                if (periodId !== null) {
                  actions.toggleFavourite(
                    { kind: 'period', sessionId: session.id, periodId },
                    isFavourite,
                  );
                }
              }}
            >
              {isFavourite ? '❤️ Period favourite' : '♡ Add to period favourites'}
            </button>
            {slots && <SlotCount slots={slots} />}
            <button
              type="button"
              className="danger"
              disabled={!canDelete || actions.pending}
              title={canDelete ? undefined : 'An entry keeps at least one session'}
              onClick={() => {
                if (window.confirm(`Delete session ${String(number)}?`)) {
                  actions.remove(session);
                }
              }}
            >
              Delete
            </button>
          </div>
        </>
      )}
    </li>
  );
}

/** The entry's sessions, newest first, each editable in place. */
export function SessionsTab({
  entry,
  periods,
  platforms,
  actions,
}: {
  entry: EntryOut;
  periods: readonly PeriodOut[];
  platforms: readonly PlatformOut[];
  actions: SessionActions;
}) {
  const sessions = newestFirst(entry.sessions);
  return (
    <div className="sessions-tab">
      <div className="form-actions">
        <button type="button" disabled={actions.pending} onClick={actions.add}>
          ＋ Queue a {REPLAY_NOUN[entry.work.medium]}
        </button>
        <span className="muted">Adds a new Backlog session.</span>
      </div>
      <ol className="session-list">
        {sessions.map((session, index) => (
          <SessionCard
            key={session.id}
            session={session}
            unit={entry.work.progress_unit}
            total={entry.work.progress_total}
            number={sessions.length - index}
            canDelete={entry.sessions.length > 1}
            periods={periods}
            platforms={platforms}
            actions={actions}
          />
        ))}
      </ol>
    </div>
  );
}
