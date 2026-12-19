import { describe, expect, it } from 'vitest';

import { makeHit } from './__fixtures__/search.ts';
import { formProblems, hitLabel, INITIAL_FORM, quickAddBody, startForm } from './quickAddForm.ts';

const HIT = { hit: makeHit() };
const MANUAL = { manual: true } as const;

describe('quickAddBody', () => {
  it('sends a hit to the backlog with its ids, release date and priority', () => {
    expect(quickAddBody('game', HIT, { ...INITIAL_FORM, priority: 2, note: 'ignored' })).toEqual({
      medium: 'game',
      details: {},
      force: false,
      title: 'Hades',
      polish_title: null,
      release_date: '2018-12-06',
      release_precision: 'day',
      external_ids: { steam: '1145360', wikidata: 'Q63206035' },
      priority: 2,
    });
  });

  it('sends a done entry with its status, both ratings and the trimmed note', () => {
    const state = {
      ...INITIAL_FORM,
      mode: 'done' as const,
      priority: 3,
      status: 'dropped' as const,
      quality: 3.5,
      enjoyment: 2,
      note: '  Too hard.  ',
    };
    const body = quickAddBody('game', HIT, state);

    expect(body.done).toEqual({ status: 'dropped', quality: 3.5, enjoyment: 2, note: 'Too hard.' });
    expect(body.priority).toBeUndefined();
    expect(quickAddBody('game', HIT, { ...state, note: '   ' }).done?.note).toBeNull();
  });

  it('builds a manual entry from the typed title, Polish title and year', () => {
    const state = { ...startForm(MANUAL, ' P.T. '), polishTitle: ' ', year: '2014' };
    expect(quickAddBody('game', MANUAL, state)).toMatchObject({
      title: 'P.T.',
      polish_title: null,
      release_date: '2014-01-01',
      release_precision: 'year',
      external_ids: {},
    });
    expect(quickAddBody('game', MANUAL, { ...state, year: '' })).toMatchObject({
      release_date: null,
      release_precision: 'unknown',
    });
  });
});

describe('formProblems', () => {
  it('needs a title and a four-digit year for a manual entry only', () => {
    expect(formProblems(INITIAL_FORM, HIT)).toEqual([]);
    expect(formProblems({ ...INITIAL_FORM, year: '14' }, MANUAL)).toEqual([
      'Enter a title.',
      'The year has four digits.',
    ]);
    expect(formProblems({ ...INITIAL_FORM, title: 'P.T.', year: '2014' }, MANUAL)).toEqual([]);
  });
});

describe('startForm and hitLabel', () => {
  it('starts a manual entry with the search text, a hit with nothing typed', () => {
    expect(startForm(MANUAL, ' Celeste ').title).toBe('Celeste');
    expect(startForm(HIT, 'Celeste').title).toBe('');
  });

  it('labels a hit with its year when known', () => {
    expect(hitLabel({ title: 'Hades', year: 2018 })).toBe('Hades (2018)');
    expect(hitLabel({ title: 'Hades II', year: null })).toBe('Hades II');
  });
});
