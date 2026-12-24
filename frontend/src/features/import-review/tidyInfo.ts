// "Sessions to tidy" on the IMPORT REVIEW page: give finished / dropped sessions a PERIOD and
// split UNSPLIT ratings in bulk, one Save per row (24/12/2026).
import type { Medium, SessionIn, TidySession } from '../../shared/api/client.ts';

export interface TidyDraft {
  readonly periodId: string | null;
  readonly quality: number | null;
  readonly enjoyment: number | null;
}

export function startDraft(row: TidySession): TidyDraft {
  return { periodId: null, quality: row.quality, enjoyment: row.enjoyment };
}

/** The PATCH body for a row's Save, or null while nothing would change. An UNSPLIT row always
 * confirms its ratings as shown (they become the separate quality and enjoyment). */
export function tidyBody(row: TidySession, draft: TidyDraft): SessionIn | null {
  const body: SessionIn = { confirm_split: row.unsplit };
  if (row.needs_period && draft.periodId !== null) {
    body.period_id = draft.periodId;
  }
  if (row.unsplit) {
    if (draft.quality !== null) {
      body.quality = draft.quality;
    }
    if (draft.enjoyment !== null) {
      body.enjoyment = draft.enjoyment;
    }
  }
  return body.period_id === undefined && !row.unsplit ? null : body;
}

export function tidyOfMedium(
  rows: readonly TidySession[],
  medium: Medium | 'all',
): readonly TidySession[] {
  return medium === 'all' ? rows : rows.filter((row) => row.medium === medium);
}
