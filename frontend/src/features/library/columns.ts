// Table columns. Each medium lists its default columns; the cover column is always shown.
import type { Medium } from '../../shared/api/client.ts';

export type ColumnId =
  | 'title'
  | 'year'
  | 'platform'
  | 'length'
  | 'priority'
  | 'score'
  | 'status'
  | 'quality'
  | 'enjoyment'
  | 'hof'
  | 'note';

export interface Column {
  readonly id: ColumnId;
  readonly label: string;
  readonly numeric: boolean;
}

export const COLUMNS: Record<ColumnId, Column> = {
  title: { id: 'title', label: 'Title', numeric: false },
  year: { id: 'year', label: 'Year', numeric: true },
  platform: { id: 'platform', label: 'Platform', numeric: false },
  length: { id: 'length', label: 'Length', numeric: true },
  priority: { id: 'priority', label: 'Priority', numeric: true },
  score: { id: 'score', label: 'Score', numeric: true },
  status: { id: 'status', label: 'Status', numeric: false },
  quality: { id: 'quality', label: 'Quality', numeric: true },
  enjoyment: { id: 'enjoyment', label: 'Enjoyment', numeric: true },
  hof: { id: 'hof', label: 'HoF', numeric: false },
  note: { id: 'note', label: 'Note', numeric: false },
};

const GAME_COLUMNS: readonly ColumnId[] = [
  'title',
  'year',
  'platform',
  'length',
  'priority',
  'score',
  'status',
  'quality',
  'enjoyment',
  'hof',
  'note',
];

/** Default columns per medium; media without their own set use the games set until their stage. */
export const DEFAULT_COLUMNS: Partial<Record<Medium, readonly ColumnId[]>> = { game: GAME_COLUMNS };

/** The 3 fields a compact (phone) row shows under the title. */
export const COMPACT_FIELDS: readonly ColumnId[] = ['status', 'enjoyment', 'score'];

/** Every column the picker offers, in its default order. */
export const ALL_COLUMN_IDS = Object.keys(COLUMNS) as readonly ColumnId[];

/** The column that can't be hidden. */
export const REQUIRED_COLUMN: ColumnId = 'title';

export function defaultColumnIds(medium: Medium): readonly ColumnId[] {
  return DEFAULT_COLUMNS[medium] ?? GAME_COLUMNS;
}

export function columnsFor(medium: Medium): readonly Column[] {
  return defaultColumnIds(medium).map((id) => COLUMNS[id]);
}
