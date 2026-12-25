// HALL OF FAME conflicts (409 from an add): a full list needs a removal, an OVER CAP list a trim.
import { ApiError, type HofConflict } from '../../shared/api/client.ts';

/** What was being added: the entry to 🏆, or a session to its period's ❤️. */
export type HofTarget =
  | { readonly kind: 'all_time'; readonly entryId: string }
  | { readonly kind: 'period'; readonly sessionId: string; readonly periodId: string };

export function hofConflict(error: unknown): HofConflict | null {
  if (!(error instanceof ApiError) || error.status !== 409) {
    return null;
  }
  const detail = error.detail as Partial<HofConflict> | null | undefined;
  if (
    typeof detail !== 'object' ||
    detail === null ||
    (detail.reason !== 'full' && detail.reason !== 'over_cap') ||
    !Array.isArray(detail.candidates)
  ) {
    return null;
  }
  return detail as HofConflict;
}

/** How many items a trim must remove so the list is back within its cap. */
export function trimNeeded(count: number, cap: number): number {
  return Math.max(0, count - cap);
}
