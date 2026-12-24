// Editing a WORK on the Details tab (stage 29): the draft, the PATCH body with only the changed
// fields, the locks the API reports, and the external-ID rows. Pure, so it is tested alone.
import { ApiError, type WorkOut, type WorkPatch } from '../../shared/api/client.ts';
import { columnLabel, formatNumber } from '../library/index.ts';
import { formatPreciseDate, type PreciseDate } from './dates.ts';

/** The editable WORK fields, as the API names them (also their lock names). */
export type WorkField = 'original_title' | 'polish_title' | 'creators' | 'release_date' | 'length';

export const FIELD_LABELS: Record<WorkField, string> = {
  original_title: 'Original title',
  polish_title: 'Polish title',
  creators: 'Creators',
  release_date: 'Release',
  length: 'Length',
};

/** A field's label for this WORK: the creators are its MEDIUM's (Artist, Author, Director…). */
export function fieldLabel(work: WorkOut, field: WorkField): string {
  return field === 'creators' ? columnLabel('creator', work.medium) : FIELD_LABELS[field];
}

/** The fields the Details tab lists and edits (no creators for a MEDIUM without them). */
export function workFields(work: WorkOut): readonly WorkField[] {
  const fields: WorkField[] = ['original_title', 'polish_title', 'release_date', 'length'];
  if (work.creator_detail !== null) {
    fields.splice(2, 0, 'creators');
  }
  return fields;
}

/** Typed creators, one per line (a name may hold a comma: "Tyler, the Creator"). */
export function parseCreators(text: string): string[] {
  const names = text.split('\n').map((name) => name.trim());
  return [...new Set(names.filter((name) => name !== ''))];
}

export const ID_LOCK_PREFIX = 'ids:';

export interface WorkDraft {
  readonly originalTitle: string;
  readonly polishTitle: string;
  readonly creators: string; // one per line, as typed
  readonly release: PreciseDate;
  readonly length: string; // as typed
}

export function draftOf(work: WorkOut): WorkDraft {
  return {
    originalTitle: work.original_title,
    polishTitle: work.polish_title ?? '',
    creators: work.creators.join('\n'),
    release: { date: work.release_date, precision: work.release_precision },
    length: work.length === null ? '' : String(work.length),
  };
}

/** The typed LENGTH: empty = unknown (null); anything not a number ≥ 0 is undefined. */
function parseLength(text: string): number | null | undefined {
  const trimmed = text.trim().replace(',', '.');
  if (trimmed === '') {
    return null;
  }
  const value = Number(trimmed);
  return Number.isFinite(value) && value >= 0 ? value : undefined;
}

/** What is wrong with the draft, or null when it can be saved. */
export function draftError(draft: WorkDraft): string | null {
  if (draft.originalTitle.trim() === '') {
    return 'The title cannot be empty.';
  }
  if (parseLength(draft.length) === undefined) {
    return 'Length must be a number (0 or more), or empty for unknown.';
  }
  if (draft.release.precision !== 'unknown' && draft.release.date === null) {
    return 'Type the release date, or set its precision to Unknown.';
  }
  return null;
}

/** The PATCH body: only the fields that changed (each one sent gets locked); null = no change. */
export function workPatch(work: WorkOut, draft: WorkDraft): WorkPatch | null {
  const body: WorkPatch = {};
  const title = draft.originalTitle.trim();
  if (title !== work.original_title) {
    body.original_title = title;
  }
  const polish = draft.polishTitle.trim() || null;
  if (polish !== work.polish_title) {
    body.polish_title = polish;
  }
  const creators = parseCreators(draft.creators);
  if (work.creator_detail !== null && creators.join('\n') !== work.creators.join('\n')) {
    body.creators = creators;
  }
  const { date, precision } = draft.release;
  if (date !== work.release_date || precision !== work.release_precision) {
    body.release_date = precision === 'unknown' ? null : date;
    body.release_precision = precision;
  }
  const length = parseLength(draft.length);
  if (length !== undefined && length !== work.length) {
    body.length = length;
  }
  return Object.keys(body).length > 0 ? body : null;
}

export function isLocked(work: WorkOut, field: string): boolean {
  return field in work.locks;
}

/** The value "Revert to fetched" brings back, for its tooltip. */
export function fetchedText(work: WorkOut, field: WorkField): string {
  const value: unknown = work.locks[field];
  if (field === 'release_date') {
    const release = (value ?? {}) as { date?: string | null; precision?: string };
    const text = formatPreciseDate({
      date: release.date ?? null,
      precision: (release.precision ?? 'unknown') as PreciseDate['precision'],
    });
    return text ?? 'Unknown';
  }
  if (Array.isArray(value)) {
    return value.length > 0 ? value.map(String).join(', ') : 'empty';
  }
  if (value === null || value === undefined || value === '') {
    return field === 'length' ? 'Unknown' : 'empty';
  }
  if (field === 'length' && typeof value === 'number') {
    return `${formatNumber(value)} ${work.length_unit}`;
  }
  return String(value as string);
}

// --- External IDs ---------------------------------------------------------------------------

export interface IdRow {
  readonly key: number; // stable React key
  readonly source: string;
  readonly value: string;
}

export function idRows(work: WorkOut): IdRow[] {
  return work.external_ids.map((id, index) => ({ key: index, source: id.source, value: id.value }));
}

/** The PUT body from the edited rows, or an error message (an empty value, a source twice). */
export function idsBody(rows: readonly IdRow[]): Record<string, string> | string {
  const body: Record<string, string> = {};
  for (const row of rows) {
    const value = row.value.trim();
    if (row.source === '' || value === '') {
      return 'Each ID needs a source and a value (remove the row to delete an ID).';
    }
    if (row.source in body) {
      return `${row.source} is listed twice.`;
    }
    body[row.source] = value;
  }
  return body;
}

/** The sources whose ID was edited by hand (locked against enrichment). */
export function lockedIdSources(work: WorkOut): string[] {
  return Object.keys(work.locks)
    .filter((field) => field.startsWith(ID_LOCK_PREFIX))
    .map((field) => field.slice(ID_LOCK_PREFIX.length))
    .sort();
}

/** The entry that already has the ID, from a 409 answer; null for any other error. */
export function takenBy(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.status !== 409) {
    return null;
  }
  const entryId = (error.detail as { entry_id?: unknown } | null)?.entry_id;
  return typeof entryId === 'string' ? entryId : null;
}

// --- Enrich / refresh -----------------------------------------------------------------------

/** One line on what a finished Enrich job did, from its result's enrichment report. */
export function enrichSummary(result: unknown): string {
  const report = (result as { enrichment?: Record<string, unknown> } | null)?.enrichment;
  const counts = (report?.counts ?? {}) as Record<string, number>;
  const parts: string[] = [];
  if (counts['refreshed from sources'] || counts['details fetched by id']) {
    parts.push(
      Number(report?.updated ?? 0) > 0 ? 'Updated from the sources' : 'Already up to date',
    );
  }
  if (counts['sent to review']) {
    parts.push('No sure match: see Import review');
  }
  const kept = counts['kept your edit'] ?? 0;
  if (kept > 0) {
    parts.push(`kept ${String(kept)} edited field${kept === 1 ? '' : 's'}`);
  }
  const warnings = (report?.warnings ?? []) as string[];
  if (parts.length === 0 && warnings.length > 0) {
    parts.push(warnings.join('; '));
  }
  const cover = (result as { cover?: { message?: unknown } | null } | null)?.cover;
  if (typeof cover?.message === 'string') {
    parts.push(cover.message);
  }
  return parts.length > 0 ? `${parts.join('; ')}.` : 'Done.';
}
