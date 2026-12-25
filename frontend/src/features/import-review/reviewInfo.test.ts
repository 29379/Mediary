import { describe, expect, it } from 'vitest';

import { makeHit } from '../quick-add/__fixtures__/search.ts';
import { enrichmentSummary } from './reviewApi.ts';
import {
  itemMedium,
  conflictFields,
  hitAsCandidate,
  primaryCandidate,
  readConflict,
  readMatch,
  scoreText,
} from './reviewInfo.ts';

describe('review candidates', () => {
  it('reads a match candidate and tolerates missing or odd fields', () => {
    expect(
      readMatch({ source: 'rawg', title: 'Hades', year: 2020, score: 0.914, cover_url: '' }),
    ).toEqual({
      source: 'rawg',
      title: 'Hades',
      polishTitle: null,
      year: 2020,
      coverUrl: null,
      kind: null,
      score: 0.914,
    });
    expect(readMatch({ year: '2020' })).toMatchObject({ title: '(untitled)', year: null });
    expect(scoreText(0.914)).toBe('91 % title match');
    expect(scoreText(null)).toBeNull();
  });

  it('reads a conflict value', () => {
    expect(readConflict({ source: 'rawg', value: 9 })).toEqual({ source: 'rawg', value: '9' });
    expect(readConflict({ value: { stars: 4 } }).value).toBe('{"stars":4}');
  });

  it('turns a search hit into a candidate the enrichment can fetch', () => {
    expect(hitAsCandidate(makeHit())).toMatchObject({
      source: 'steam',
      source_id: '1145360',
      title: 'Hades',
      external_ids: { steam: '1145360', wikidata: 'Q63206035' },
      score: null,
    });
  });

  it('needs a pick for both ratings', () => {
    expect(conflictFields({ quality: 0 })).toBeNull();
    expect(conflictFields({ quality: 0, enjoyment: 1 })).toEqual({ quality: 0, enjoyment: 1 });
  });

  it('summarises an enrichment report', () => {
    expect(
      enrichmentSummary({ updated: 2, skipped: 1, counts: { 'matched from review': 2 } }),
    ).toBe('updated 2, skipped 1 · matched from review 2');
    expect(enrichmentSummary(null)).toBeNull();
  });
});

describe('itemMedium', () => {
  it('reads the payload medium first, then the importer', () => {
    expect(itemMedium('enrichment', { medium: 'film' })).toBe('film');
    expect(itemMedium('enrichment', {})).toBe('game');
    expect(itemMedium('enrichment', { medium: 'nonsense' })).toBe('game');
    expect(itemMedium('unknown', {})).toBeNull();
  });

  it('knows the film importers', () => {
    expect(itemMedium('letterboxd', {})).toBe('film');
    expect(itemMedium('filmweb', {})).toBe('film');
  });
});

describe('primaryCandidate', () => {
  const steamNew = readMatch({ source: 'steam', title: 'Hades', kind: 'new entry' });
  const library = (title: string) => readMatch({ source: 'library', title });

  it('points at the library game with the same title, not the new entry', () => {
    expect(primaryCandidate('HADES™', [steamNew, library('Celeste'), library('Hades')])).toBe(2);
  });

  it('keeps the first candidate otherwise', () => {
    expect(primaryCandidate('Hades', [steamNew, library('Hades II')])).toBe(0);
    expect(primaryCandidate('Hades', [readMatch({ source: 'rawg', title: 'Hades' })])).toBe(0);
    expect(primaryCandidate('Hades', [])).toBe(0);
  });
});
