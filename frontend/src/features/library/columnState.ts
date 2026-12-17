// Pure column-picker state: which columns a VIEW shows, in which order.
import type { Medium } from '../../shared/api/client.ts';
import { COLUMNS, REQUIRED_COLUMN, defaultColumnIds, type ColumnId } from './columns.ts';

function isColumnId(value: string): value is ColumnId {
  return Object.hasOwn(COLUMNS, value);
}

/**
 * A VIEW's stored column list → known column ids, without duplicates, always with the title.
 * An empty list means the medium's defaults.
 */
export function parseColumns(stored: readonly string[], medium: Medium): readonly ColumnId[] {
  const known = [...new Set(stored.filter(isColumnId))];
  if (known.length === 0) {
    return defaultColumnIds(medium);
  }
  return known.includes(REQUIRED_COLUMN) ? known : [REQUIRED_COLUMN, ...known];
}

/** Show a hidden column (at the end) or hide a shown one; the title stays. */
export function toggleColumn(columns: readonly ColumnId[], id: ColumnId): readonly ColumnId[] {
  if (columns.includes(id)) {
    return id === REQUIRED_COLUMN ? columns : columns.filter((column) => column !== id);
  }
  return [...columns, id];
}

/** Move a shown column by `delta` places, clamped to the ends. */
export function moveColumn(
  columns: readonly ColumnId[],
  id: ColumnId,
  delta: number,
): readonly ColumnId[] {
  const from = columns.indexOf(id);
  if (from === -1) {
    return columns;
  }
  const to = Math.min(Math.max(from + delta, 0), columns.length - 1);
  if (to === from) {
    return columns;
  }
  const next = [...columns];
  next.splice(from, 1);
  next.splice(to, 0, id);
  return next;
}

export function sameColumns(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((value, index) => value === b[index]);
}
