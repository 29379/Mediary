import { describe, expect, it } from 'vitest';

import { LIBRARY } from './__fixtures__/library.ts';
import { filterGroups, searchKey } from './librarySearch.ts';

describe('library search (stage 11 note)', () => {
  it('ignores case and Polish / other diacritics', () => {
    expect(searchKey('  Żółć Pokémon ')).toBe('zolc pokemon');
  });

  it('keeps only matching rows, by original or Polish title, and drops empty groups', () => {
    const titles = (query: string) =>
      filterGroups(LIBRARY.groups, query).map((g) => [g.key, g.count, g.items.map((i) => i.title)]);
    expect(titles('silent')).toEqual([['backlog', 1, ['Silent Hill']]]);
    expect(titles('cicha gora')).toEqual([['backlog', 1, ['Silent Hill']]]);
    expect(titles('game')).toEqual([
      ['backlog', 1, ['Mystery Game']],
      ['unreleased', 1, ['Future Game']],
    ]);
    expect(titles('nothing like this')).toEqual([]);
    expect(filterGroups(LIBRARY.groups, '   ')).toBe(LIBRARY.groups);
  });
});
