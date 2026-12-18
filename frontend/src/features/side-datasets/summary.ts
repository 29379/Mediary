// The summary card of a SUBJECT linked to an ENTRY: rated count, mean, best / worst items.
import type { SideItem } from '../../shared/api/client.ts';

export interface SubjectSummary {
  readonly rated: number;
  readonly unrated: number;
  readonly mean: number | null;
  readonly best: readonly SideItem[];
  readonly worst: readonly SideItem[];
}

/** Rated = rating ≥ the dataset's lowest valid rating (the stats' rule). Ties all count as best / worst. */
export function summarise(items: readonly SideItem[], minValidRating: number): SubjectSummary {
  const rated = items.filter((item) => item.rating >= minValidRating);
  if (rated.length === 0) {
    return { rated: 0, unrated: items.length, mean: null, best: [], worst: [] };
  }
  const ratings = rated.map((item) => item.rating);
  const max = Math.max(...ratings);
  const min = Math.min(...ratings);
  return {
    rated: rated.length,
    unrated: items.length - rated.length,
    mean: ratings.reduce((sum, r) => sum + r, 0) / rated.length,
    best: rated.filter((item) => item.rating === max),
    worst: min === max ? [] : rated.filter((item) => item.rating === min),
  };
}
