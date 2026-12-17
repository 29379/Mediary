import { describe, expect, it } from 'vitest';

import { defaultColumnIds } from './columns.ts';
import { moveColumn, parseColumns, sameColumns, toggleColumn } from './columnState.ts';

describe('column state', () => {
  it('parses stored columns: unknown ids dropped, duplicates removed, title kept', () => {
    expect(parseColumns(['score', 'bogus', 'score', 'year'], 'game')).toEqual([
      'title',
      'score',
      'year',
    ]);
    expect(parseColumns(['year', 'title'], 'game')).toEqual(['year', 'title']);
    expect(parseColumns([], 'game')).toEqual(defaultColumnIds('game'));
  });

  it('hides and shows columns, but never the title', () => {
    const columns = ['title', 'year', 'score'] as const;
    expect(toggleColumn(columns, 'year')).toEqual(['title', 'score']);
    expect(toggleColumn(columns, 'note')).toEqual(['title', 'year', 'score', 'note']);
    expect(toggleColumn(columns, 'title')).toBe(columns);
  });

  it('moves a column, clamped to the ends', () => {
    const columns = ['title', 'year', 'score'] as const;
    expect(moveColumn(columns, 'score', -1)).toEqual(['title', 'score', 'year']);
    expect(moveColumn(columns, 'title', -1)).toBe(columns);
    expect(moveColumn(columns, 'title', 5)).toEqual(['year', 'score', 'title']);
    expect(moveColumn(columns, 'note', 1)).toBe(columns);
    expect(sameColumns(columns, ['title', 'year', 'score'])).toBe(true);
    expect(sameColumns(columns, ['title', 'score', 'year'])).toBe(false);
  });
});
