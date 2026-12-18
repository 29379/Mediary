// The scope form (pure): form text ↔ TierScope. The scope only suggests tray candidates.
import type { Status } from '../../shared/api/client.ts';
import type { TierScope } from './types.ts';

export interface ScopeDraft {
  readonly statuses: readonly Status[];
  readonly periodId: string;
  readonly yearFrom: string;
  readonly yearTo: string;
}

export const EMPTY_SCOPE: ScopeDraft = { statuses: [], periodId: '', yearFrom: '', yearTo: '' };

export function scopeDraftOf(scope: TierScope): ScopeDraft {
  const year = (value: number | null | undefined) => (value == null ? '' : String(value));
  return {
    statuses: scope.statuses,
    periodId: scope.period_id ?? '',
    yearFrom: year(scope.release_year_from),
    yearTo: year(scope.release_year_to),
  };
}

function parseYear(text: string): number | null | 'bad' {
  const trimmed = text.trim();
  if (trimmed === '') {
    return null;
  }
  return /^\d{4}$/.test(trimmed) ? Number(trimmed) : 'bad';
}

/** The scope to send, or an error message. */
export function scopeOf(draft: ScopeDraft): { scope: TierScope } | { error: string } {
  const from = parseYear(draft.yearFrom);
  const to = parseYear(draft.yearTo);
  if (from === 'bad' || to === 'bad') {
    return { error: 'Release years are four digits.' };
  }
  if (from !== null && to !== null && from > to) {
    return { error: 'The first release year is after the last.' };
  }
  return {
    scope: {
      statuses: [...draft.statuses],
      period_id: draft.periodId === '' ? null : draft.periodId,
      release_year_from: from,
      release_year_to: to,
    },
  };
}

export function toggleStatus(statuses: readonly Status[], status: Status): Status[] {
  return statuses.includes(status) ? statuses.filter((s) => s !== status) : [...statuses, status];
}
