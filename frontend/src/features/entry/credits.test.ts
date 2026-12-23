import { describe, expect, it } from 'vitest';

import { allCredits, creditsFor } from './credits.ts';

describe('SOURCE credits', () => {
  it('credits TMDB for a film by its external ID name (trap F4)', () => {
    expect(creditsFor(['tmdb_movie', 'wikidata']).map((c) => c.source)).toEqual(['tmdb_movie']);
    expect(creditsFor(['tmdb'])).toEqual([]);
  });

  it('lists each credit once for the Settings page', () => {
    const texts = allCredits().map((credit) => credit.text);
    expect(texts).toHaveLength(3); // RAWG, TMDB (films and TV share it), TVmaze
    expect(texts.some((text) => text.includes('TMDB'))).toBe(true);
  });

  it('credits TMDB and TVmaze for a TV show (stage 38)', () => {
    expect(creditsFor(['tmdb_tv', 'tvmaze', 'imdb']).map((c) => c.source)).toEqual([
      'tmdb_tv',
      'tvmaze',
    ]);
  });
});
