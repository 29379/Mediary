// Reading IMPORT REVIEW items. Candidates are free-form JSON, so every field is checked.
import type { Medium, SearchHit } from '../../shared/api/client.ts';
import { MEDIUM_CHIPS } from '../library/media.ts';

type Raw = Record<string, unknown>;

/** A match candidate as the enrichment queues it (`candidate_payload` in the backend). */
export interface MatchCandidate {
  readonly source: string;
  readonly title: string;
  readonly polishTitle: string | null;
  readonly year: number | null;
  readonly coverUrl: string | null;
  readonly kind: string | null;
  readonly score: number | null;
}

/** A conflict candidate: one SOURCE's value for the field in question. */
export interface ConflictValue {
  readonly source: string;
  readonly value: string;
}

function text(raw: Raw, key: string): string | null {
  const value = raw[key];
  return typeof value === 'string' && value !== '' ? value : null;
}

function number(raw: Raw, key: string): number | null {
  const value = raw[key];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

export function readMatch(raw: Raw): MatchCandidate {
  return {
    source: text(raw, 'source') ?? 'unknown source',
    title: text(raw, 'title') ?? '(untitled)',
    polishTitle: text(raw, 'polish_title'),
    year: number(raw, 'year'),
    coverUrl: text(raw, 'cover_url'),
    kind: text(raw, 'kind'),
    score: number(raw, 'score'),
  };
}

export function readConflict(raw: Raw): ConflictValue {
  const value = raw.value;
  const shown =
    typeof value === 'number' || typeof value === 'string' ? String(value) : JSON.stringify(value);
  return { source: text(raw, 'source') ?? 'unknown source', value: shown };
}

/** A title folded for a loose "same title" check: case, accents, punctuation, ™ / ®. */
function foldTitle(title: string): string {
  return title
    .replace(/[™®©]/gu, '')
    .normalize('NFKD')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
}

/** Which button is the main one in a match item (stage 46): an importer's "new entry"
 * candidate (index 0) is never the default when a library game has the same title, so a
 * hasty confirm can't split one game in two. Returns the candidate index to highlight. */
export function primaryCandidate(itemTitle: string, candidates: readonly MatchCandidate[]): number {
  if (candidates[0]?.kind !== 'new entry') return 0;
  const wanted = foldTitle(itemTitle);
  const same = candidates.findIndex(
    (candidate, index) =>
      index > 0 && candidate.source === 'library' && foldTitle(candidate.title) === wanted,
  );
  return same === -1 ? 0 : same;
}

/** "92 % title match"; nothing for a candidate added by hand. */
export function scoreText(score: number | null): string | null {
  return score === null ? null : `${String(Math.round(score * 100))} % title match`;
}

/** A manual search hit as a review candidate, in the shape the enrichment applies. */
export function hitAsCandidate(hit: SearchHit): Raw {
  return {
    source: hit.source,
    source_id: hit.source_id,
    title: hit.title,
    polish_title: hit.polish_title,
    year: hit.year,
    external_ids: hit.external_ids,
    cover_url: hit.cover_url,
    kind: hit.kind,
    score: null,
  };
}

/** Rating fields a conflict decides, with labels. */
export const CONFLICT_FIELDS = [
  { key: 'quality', label: 'Quality' },
  { key: 'enjoyment', label: 'Enjoyment' },
] as const;

export type ConflictField = (typeof CONFLICT_FIELDS)[number]['key'];

/** A field → candidate index map, ready for `fields`; null until every field has a pick. */
export function conflictFields(
  picks: Partial<Record<ConflictField, number>>,
): Record<ConflictField, number> | null {
  const { quality, enjoyment } = picks;
  return quality === undefined || enjoyment === undefined ? null : { quality, enjoyment };
}

/** The MEDIUM each importer's rows belong to, for the manual search (a later importer adds its own). */
export const IMPORTER_MEDIUM: Readonly<Record<string, Medium>> = {
  enrichment: 'game',
  filmweb: 'film',
  glitchwave: 'game',
  hltb: 'game',
  letterboxd: 'film',
  metacritic: 'game',
  rym: 'album',
  spreadsheet: 'game',
  steam_owned: 'game',
};

/** The MEDIUM of a review item: its payload's `medium` (enrichment writes it for every MEDIUM
 * but games), else its importer's. */
export function itemMedium(importer: string, payload: Raw): Medium | null {
  const medium = text(payload, 'medium');
  const known = MEDIUM_CHIPS.find((chip) => chip.key === medium && chip.key !== 'all');
  return known ? (known.key as Medium) : (IMPORTER_MEDIUM[importer] ?? null);
}

/** The review filter's choice: one MEDIUM or every item. */
export type MediumFilter = Medium | 'all';

/** The items of one MEDIUM (an item of unknown medium shows only under "all"). */
export function itemsOfMedium<T extends { importer: string; payload: Raw }>(
  items: readonly T[],
  filter: MediumFilter,
): T[] {
  return filter === 'all'
    ? [...items]
    : items.filter((item) => itemMedium(item.importer, item.payload) === filter);
}

/** "(2019)" from a review item's payload, when it has a year. */
export function payloadYear(payload: Raw): number | null {
  return number(payload, 'year');
}
