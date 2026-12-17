import type { Medium } from '../../shared/api/client.ts';

export type MediumChipKey = Medium | 'all';

export interface MediumChip {
  readonly key: MediumChipKey;
  readonly label: string;
  readonly enabled: boolean;
}

/** Medium chips (README §11). Only Games is enabled in the MVP. */
export const MEDIUM_CHIPS: readonly MediumChip[] = [
  { key: 'all', label: 'All', enabled: false },
  { key: 'game', label: 'Games', enabled: true },
  { key: 'book', label: 'Books', enabled: false },
  { key: 'film', label: 'Films', enabled: false },
  { key: 'tv', label: 'TV', enabled: false },
  { key: 'album', label: 'Albums', enabled: false },
];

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

/** What a medium's items are called in counts. */
export const ITEM_NOUN: Record<Medium, [string, string]> = {
  game: ['game', 'games'],
  book: ['book', 'books'],
  film: ['film', 'films'],
  tv: ['show', 'shows'],
  album: ['album', 'albums'],
};
