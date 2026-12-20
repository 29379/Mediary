import { describe, expect, it } from 'vitest';

import { allCredits, creditsFor } from './credits.ts';

describe('SOURCE credits', () => {
  it('credits TMDB for a film by its external ID name (trap F4)', () => {
    expect(creditsFor(['tmdb_movie', 'wikidata']).map((c) => c.source)).toEqual(['tmdb_movie']);
    expect(creditsFor(['tmdb'])).toEqual([]);
  });

  it('lists each credit once for the Settings page', () => {
    const texts = allCredits().map((credit) => credit.text);
    expect(texts).toHaveLength(2);
    expect(texts.some((text) => text.includes('TMDB'))).toBe(true);
  });
});
