// Pure display helpers for library items.
import type { CopyFormat, LibraryItem, Status, WantBrief } from '../../shared/api/client.ts';
import { LENGTH_SUFFIX, PROGRESS_OF_PARTS } from './media.ts';

export const STATUS_LABELS: Record<Status, string> = {
  backlog: 'Backlog',
  in_progress: 'In progress',
  paused: 'Paused',
  finished: 'Finished',
  dropped: 'Dropped',
};

export const NONE = '–';

/** PRIORITY values, 1 = most wanted (README §5). */
export const PRIORITY_VALUES: readonly number[] = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

export const FORMAT_LABELS: Record<CopyFormat, string> = {
  physical: 'Physical',
  digital: 'Digital',
};

/** What a want line without a format reads as (any platform, any format). */
export const EITHER = 'Either';

/** WANT lines as text (stage 31): "PS5 physical, GOG digital, Either"; NONE when not wanted. */
export function wantSummary(lines: readonly WantBrief[]): string {
  if (lines.length === 0) {
    return NONE;
  }
  return lines.map((line) => (line.format ? `${line.platform} ${line.format}` : EITHER)).join(', ');
}

/** Up to two decimals, trailing zeros dropped: 6.75, 1.9, 12. */
export function formatNumber(value: number): string {
  return String(Math.round(value * 100) / 100);
}

/** Stars 0.5–5 (the API already converted from 1–10). */
export function formatStars(value: number | null): string {
  return value === null ? NONE : `${formatNumber(value)}★`;
}

/** LENGTH in its medium's unit: 17.5 h, 116 min. */
export function formatLength(item: LibraryItem): string {
  return item.length === null ? '?' : `${formatNumber(item.length)} ${LENGTH_SUFFIX[item.medium]}`;
}

/** The score breakdown's length: the hours the score counts, after the LENGTH in its own unit
 * where that isn't hours ("310 pages ≈ 7.8 h"; S36.2, beta round). */
export function breakdownLength(item: LibraryItem): string {
  const hours = `${formatNumber(item.breakdown.est_hours)} h`;
  if (item.breakdown.length_estimated) {
    return `${hours} (median, ?)`;
  }
  return LENGTH_SUFFIX[item.medium] === 'h' || item.length === null
    ? hours
    : `${formatLength(item)} ≈ ${hours}`;
}

/** The latest session's PROGRESS: "12 / 24 episodes" where it counts parts (TV), else in the
 * LENGTH unit ("3.5 h"). */
export function formatProgress(item: LibraryItem): string {
  if (item.progress === null) {
    return NONE;
  }
  const unit = PROGRESS_OF_PARTS[item.medium];
  if (unit === undefined) {
    return `${formatNumber(item.progress)} ${LENGTH_SUFFIX[item.medium]}`;
  }
  const total = item.parts === null ? '' : ` / ${String(item.parts)}`;
  return `${formatNumber(item.progress)}${total} ${unit}`;
}

export function formatYear(item: LibraryItem): string {
  return item.release_year === null ? NONE : String(item.release_year);
}

/** The title not shown first (original or Polish), when it differs. */
export function secondaryTitle(item: LibraryItem): string | null {
  const other = item.title === item.original_title ? item.polish_title : item.original_title;
  return other && other !== item.title ? other : null;
}

export function countLabel(count: number, [one, many]: [string, string]): string {
  return `${String(count)} ${count === 1 ? one : many}`;
}
