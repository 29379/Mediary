// The session editor's draft and the PATCH body it turns into (only changed fields are sent).
import type { SessionIn, SessionOut, Status } from '../../shared/api/client.ts';
import type { PreciseDate } from './dates.ts';

export interface SessionDraft {
  readonly status: Status;
  readonly start: PreciseDate;
  readonly finish: PreciseDate;
  readonly periodId: string | null;
  readonly platformId: string | null;
  readonly quality: number | null;
  readonly enjoyment: number | null;
  readonly note: string;
}

export function draftFromSession(session: SessionOut): SessionDraft {
  return {
    status: session.status,
    start: { date: session.start_date, precision: session.start_precision },
    finish: { date: session.finish_date, precision: session.finish_precision },
    periodId: session.period_id,
    platformId: session.platform_id,
    quality: session.quality,
    enjoyment: session.enjoyment,
    note: session.note ?? '',
  };
}

function sameDate(a: PreciseDate, b: PreciseDate): boolean {
  return a.date === b.date && a.precision === b.precision;
}

/** The fields of `draft` that differ from `session`, as a PATCH body; null when nothing changed. */
export function sessionPatch(session: SessionOut, draft: SessionDraft): SessionIn | null {
  const base = draftFromSession(session);
  const body: SessionIn = { confirm_split: false };
  let changed = false;
  if (draft.status !== base.status) {
    body.status = draft.status;
    changed = true;
  }
  if (!sameDate(draft.start, base.start)) {
    body.start_date = draft.start.date;
    body.start_precision = draft.start.precision;
    changed = true;
  }
  if (!sameDate(draft.finish, base.finish)) {
    body.finish_date = draft.finish.date;
    body.finish_precision = draft.finish.precision;
    changed = true;
  }
  if (draft.periodId !== base.periodId) {
    body.period_id = draft.periodId;
    changed = true;
  }
  if (draft.platformId !== base.platformId) {
    body.platform_id = draft.platformId;
    changed = true;
  }
  if (draft.quality !== base.quality) {
    body.quality = draft.quality;
    changed = true;
  }
  if (draft.enjoyment !== base.enjoyment) {
    body.enjoyment = draft.enjoyment;
    changed = true;
  }
  if (draft.note !== base.note) {
    body.note = draft.note.trim() === '' ? null : draft.note;
    changed = true;
  }
  return changed ? body : null;
}

/** Sessions newest first (highest sequence first). */
export function newestFirst(sessions: readonly SessionOut[]): SessionOut[] {
  return [...sessions].sort((a, b) => b.sequence - a.sequence);
}
