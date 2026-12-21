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
  /** PROGRESS as typed (in the MEDIUM's length unit); '' = unknown. */
  readonly progress: string;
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
    progress: session.progress === null ? '' : String(session.progress),
  };
}

/** Typed PROGRESS → its value: '' = null (unknown); undefined when it isn't a number ≥ 0. */
export function parseProgress(text: string): number | null | undefined {
  const trimmed = text.trim().replace(',', '.');
  if (trimmed === '') {
    return null;
  }
  const value = Number(trimmed);
  return Number.isFinite(value) && value >= 0 ? value : undefined;
}

/** A session with a start or finish date: its PERIOD follows the dates (README §5), so the
 * period can be picked by hand only while both are unknown. */
export function isDated(draft: Pick<SessionDraft, 'start' | 'finish'>): boolean {
  const known = (value: PreciseDate): boolean =>
    value.date !== null && value.precision !== 'unknown';
  return known(draft.start) || known(draft.finish);
}

/** Whether the period can be picked by hand: an undated, played session. A Backlog SESSION
 * has no PERIOD (README §5, stage 30); the server clears it when a session goes back. */
export function periodIsPickable(
  draft: Pick<SessionDraft, 'start' | 'finish' | 'status'>,
): boolean {
  return !isDated(draft) && draft.status !== 'backlog';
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
  if (draft.periodId !== base.periodId && periodIsPickable(draft)) {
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
  const progress = parseProgress(draft.progress);
  if (progress !== undefined && progress !== session.progress) {
    body.progress = progress;
    changed = true;
  }
  return changed ? body : null;
}

/** Sessions newest first (highest sequence first). */
export function newestFirst(sessions: readonly SessionOut[]): SessionOut[] {
  return [...sessions].sort((a, b) => b.sequence - a.sequence);
}
