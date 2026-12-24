// Table columns. Each medium lists its default columns; the cover column is always shown.
import type { Medium } from '../../shared/api/client.ts';

export type ColumnId =
  | 'title'
  | 'year'
  | 'platform'
  | 'creator'
  | 'sections'
  | 'parts'
  | 'length'
  | 'progress'
  | 'priority'
  | 'score'
  | 'status'
  | 'quality'
  | 'enjoyment'
  | 'hof'
  | 'want'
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
  creator: { id: 'creator', label: 'Creator', numeric: false },
  sections: { id: 'sections', label: 'Sections', numeric: true },
  parts: { id: 'parts', label: 'Parts', numeric: true },
  length: { id: 'length', label: 'Length', numeric: true },
  progress: { id: 'progress', label: 'Progress', numeric: true },
  priority: { id: 'priority', label: 'Priority', numeric: true },
  score: { id: 'score', label: 'Score', numeric: true },
  status: { id: 'status', label: 'Status', numeric: false },
  quality: { id: 'quality', label: 'Quality', numeric: true },
  enjoyment: { id: 'enjoyment', label: 'Enjoyment', numeric: true },
  hof: { id: 'hof', label: 'HoF', numeric: false },
  want: { id: 'want', label: 'Want', numeric: false },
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

const FILM_COLUMNS: readonly ColumnId[] = [
  'title',
  'year',
  'creator',
  'length',
  'priority',
  'score',
  'status',
  'quality',
  'enjoyment',
  'hof',
  'note',
];

const ALBUM_COLUMNS: readonly ColumnId[] = [
  'title',
  'year',
  'creator',
  'parts',
  'length',
  'priority',
  'score',
  'status',
  'quality',
  'enjoyment',
  'hof',
  'note',
];

const BOOK_COLUMNS: readonly ColumnId[] = FILM_COLUMNS; // title, year, Author, Pages, ...

const TV_COLUMNS: readonly ColumnId[] = [
  'title',
  'year',
  'creator',
  'sections',
  'parts',
  'progress',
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
export const DEFAULT_COLUMNS: Partial<Record<Medium, readonly ColumnId[]>> = {
  game: GAME_COLUMNS,
  book: BOOK_COLUMNS,
  film: FILM_COLUMNS,
  tv: TV_COLUMNS,
  album: ALBUM_COLUMNS,
};

/** Column names a medium words its own way (the creator is a film's director, an album's artist). */
const MEDIUM_LABELS: Partial<Record<Medium, Partial<Record<ColumnId, string>>>> = {
  game: { creator: 'Developer' },
  book: { creator: 'Author', length: 'Pages' },
  film: { creator: 'Director', length: 'Runtime' },
  tv: { creator: 'Creator', sections: 'Seasons', parts: 'Episodes', length: 'Runtime' },
  album: { creator: 'Artist', parts: 'Tracks', length: 'Runtime' },
};

/** The 3 fields a compact (phone) row shows under the title. */
export const COMPACT_FIELDS: readonly ColumnId[] = ['status', 'enjoyment', 'score'];

const MEDIUM_COMPACT_FIELDS: Partial<Record<Medium, readonly ColumnId[]>> = {
  book: ['status', 'enjoyment', 'creator'],
  film: ['status', 'enjoyment', 'creator'],
  tv: ['status', 'progress', 'enjoyment'],
  album: ['status', 'enjoyment', 'creator'],
};

export function compactFields(medium: Medium): readonly ColumnId[] {
  return MEDIUM_COMPACT_FIELDS[medium] ?? COMPACT_FIELDS;
}

export function columnLabel(id: ColumnId, medium: Medium): string {
  return MEDIUM_LABELS[medium]?.[id] ?? COLUMNS[id].label;
}

/** Every column, in its default order. */
export const ALL_COLUMN_IDS = Object.keys(COLUMNS) as readonly ColumnId[];

/** Columns a MEDIUM has no data for (media.toml has no `sections_detail` / `parts_detail`
 * for it), so the picker doesn't offer them (K.23, beta round). */
const MISSING_COLUMNS: Partial<Record<Medium, readonly ColumnId[]>> = {
  game: ['sections', 'parts'],
  book: ['sections', 'parts'],
  film: ['sections', 'parts'],
  album: ['sections'],
};

/** The columns the picker offers for a MEDIUM. */
export function availableColumnIds(medium: Medium): readonly ColumnId[] {
  const missing = MISSING_COLUMNS[medium] ?? [];
  return ALL_COLUMN_IDS.filter((id) => !missing.includes(id));
}

/** The column that can't be hidden. */
export const REQUIRED_COLUMN: ColumnId = 'title';

export function defaultColumnIds(medium: Medium): readonly ColumnId[] {
  return DEFAULT_COLUMNS[medium] ?? GAME_COLUMNS;
}

export function columnsFor(medium: Medium): readonly Column[] {
  return defaultColumnIds(medium).map((id) => COLUMNS[id]);
}
