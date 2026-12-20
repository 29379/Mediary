// Synthetic search hits shaped by the generated schema types.
import type { SearchHit, SearchOut } from '../../../shared/api/client.ts';

export function makeHit(overrides: Partial<SearchHit> = {}): SearchHit {
  return {
    source: 'steam',
    source_id: '1145360',
    sources: ['steam', 'wikidata'],
    title: 'Hades',
    polish_title: null,
    year: 2018,
    release_date: '2018-12-06',
    release_precision: 'day',
    external_ids: { steam: '1145360', wikidata: 'Q63206035' },
    cover_url: 'https://cdn.example/hades.jpg',
    kind: 'game',
    creators: [],
    entry_id: null,
    ...overrides,
  };
}

export function searchOut(hits: SearchHit[], warnings: string[] = []): SearchOut {
  return { hits, warnings };
}
