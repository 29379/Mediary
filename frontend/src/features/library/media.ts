import type { Medium } from '../../shared/api/client.ts';

export type MediumChipKey = Medium | 'all';

export interface MediumChip {
  readonly key: MediumChipKey;
  readonly label: string;
  readonly enabled: boolean;
}

/** Medium chips (README §11). A chip is enabled once its medium has SOURCES (films: stage 26, albums: 34, books: 36, TV: 38). */
export const MEDIUM_CHIPS: readonly MediumChip[] = [
  { key: 'all', label: 'All', enabled: false },
  { key: 'game', label: 'Games', enabled: true },
  { key: 'book', label: 'Books', enabled: true },
  { key: 'film', label: 'Movies', enabled: true },
  { key: 'tv', label: 'TV', enabled: true },
  { key: 'album', label: 'Albums', enabled: true },
];

/** The media whose chips are enabled, in chip order (for medium pickers). */
export const ENABLED_MEDIA: readonly Medium[] = MEDIUM_CHIPS.flatMap((chip) =>
  chip.enabled && chip.key !== 'all' ? [chip.key] : [],
);

/** "Games", "Movies": a medium's chip label (the `film` MEDIUM is labelled Movies, beta round). */
export function mediumLabel(medium: Medium): string {
  return MEDIUM_CHIPS.find((chip) => chip.key === medium)?.label ?? medium;
}

export function enabledMedium(key: string | undefined): Medium | null {
  const chip = MEDIUM_CHIPS.find((c) => c.key === key && c.enabled);
  return chip && chip.key !== 'all' ? chip.key : null;
}

/** Cover shapes per medium (README §8): width : height. */
const COVER_SHAPE: Record<Medium, readonly [number, number]> = {
  game: [4, 3],
  book: [2, 3],
  film: [2, 3],
  tv: [2, 3],
  album: [1, 1],
};

function mapShapes<T>(f: (width: number, height: number) => T): Record<Medium, T> {
  const entries = Object.entries(COVER_SHAPE) as [Medium, readonly [number, number]][];
  return Object.fromEntries(entries.map(([medium, [w, h]]) => [medium, f(w, h)])) as Record<
    Medium,
    T
  >;
}

/** Cover aspect ratios as CSS `aspect-ratio` values. */
export const COVER_RATIO: Record<Medium, string> = mapShapes(
  (w, h) => `${String(w)} / ${String(h)}`,
);

/** Cover aspect ratios as numbers (width ÷ height), for cropping. */
export const COVER_ASPECT: Record<Medium, number> = mapShapes((w, h) => w / h);

/** LENGTH units as shown after a number (`length_unit` in the backend's media.toml). */
export const LENGTH_SUFFIX: Record<Medium, string> = {
  game: 'h',
  book: 'pages',
  film: 'min',
  tv: 'min',
  album: 'min',
};

/** What SESSION PROGRESS counts where it isn't the LENGTH unit (`progress_unit` in the backend's
 * media.toml): TV counts episodes, out of the show's parts. */
export const PROGRESS_OF_PARTS: Partial<Record<Medium, string>> = {
  tv: 'episodes',
};

/** What doing a medium is called in labels ("Period watched", "not read yet"). */
export const PLAYED_VERB: Record<Medium, string> = {
  game: 'played',
  book: 'read',
  film: 'watched',
  tv: 'watched',
  album: 'listened',
};

/** What doing a medium again is called ("Queue a rewatch"). */
export const REPLAY_NOUN: Record<Medium, string> = {
  game: 'replay',
  book: 'reread',
  film: 'rewatch',
  tv: 'rewatch',
  album: 'relisten',
};

/** What a medium's items are called in counts. */
export const ITEM_NOUN: Record<Medium, [string, string]> = {
  game: ['game', 'games'],
  book: ['book', 'books'],
  film: ['film', 'films'],
  tv: ['show', 'shows'],
  album: ['album', 'albums'],
};
