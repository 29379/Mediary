import { describe, expect, it } from 'vitest';

import { ApiError } from '../../shared/api/client.ts';
import { makeEntry } from './__fixtures__/entry.ts';
import {
  draftError,
  draftOf,
  enrichSummary,
  fetchedText,
  fieldLabel,
  idRows,
  idsBody,
  lockedIdSources,
  takenBy,
  workFields,
  workPatch,
} from './workDraft.ts';

const work = makeEntry().work;

describe('workPatch', () => {
  it('sends only the changed fields', () => {
    const draft = { ...draftOf(work), originalTitle: ' Outer Wilds DLC ', length: '24,5' };
    expect(workPatch(work, draft)).toEqual({ original_title: 'Outer Wilds DLC', length: 24.5 });
  });

  it('is null when nothing changed', () => {
    expect(workPatch(work, draftOf(work))).toBeNull();
  });

  it('sends the release with its precision, and clears to unknown', () => {
    const year = { ...draftOf(work), release: { date: '2019-01-01', precision: 'year' as const } };
    expect(workPatch(work, year)).toEqual({
      release_date: '2019-01-01',
      release_precision: 'year',
    });
    const unknown = { ...draftOf(work), release: { date: null, precision: 'unknown' as const } };
    expect(workPatch(work, unknown)).toEqual({ release_date: null, release_precision: 'unknown' });
  });

  it('clears the Polish title and LENGTH with empty input', () => {
    const polished = { ...work, polish_title: 'Zewnętrzne' };
    expect(workPatch(polished, { ...draftOf(polished), polishTitle: ' ', length: '' })).toEqual({
      polish_title: null,
      length: null,
    });
  });
});

describe('creators (beta round)', () => {
  it('sends the typed names, one per line, trimmed and without repeats', () => {
    const draft = { ...draftOf(work), creators: ' Mobius Digital \nAnnapurna\n\nAnnapurna' };
    expect(workPatch(work, draft)).toEqual({ creators: ['Mobius Digital', 'Annapurna'] });
    expect(workPatch(work, { ...draftOf(work), creators: '' })).toEqual({ creators: [] });
  });

  it('labels them per MEDIUM and leaves them out where a MEDIUM has none', () => {
    const album = { ...work, medium: 'album' as const, creator_detail: 'artists' };
    expect(fieldLabel(album, 'creators')).toBe('Artist');
    expect(workFields(work)).toContain('creators');
    expect(workFields({ ...work, creator_detail: null })).not.toContain('creators');
  });

  it('shows the fetched names Revert brings back', () => {
    expect(fetchedText({ ...work, locks: { creators: ['Mobius'] } }, 'creators')).toBe('Mobius');
    expect(fetchedText({ ...work, locks: { creators: [] } }, 'creators')).toBe('empty');
  });
});

describe('draftError', () => {
  it('refuses a blank title, a bad length and a missing date', () => {
    expect(draftError(draftOf(work))).toBeNull();
    expect(draftError({ ...draftOf(work), originalTitle: '  ' })).toMatch(/title/);
    expect(draftError({ ...draftOf(work), length: 'abc' })).toMatch(/Length/);
    expect(draftError({ ...draftOf(work), length: '-2' })).toMatch(/Length/);
    expect(draftError({ ...draftOf(work), release: { date: null, precision: 'day' } })).toMatch(
      /release/,
    );
  });
});

describe('locks', () => {
  const locked = {
    ...work,
    locks: {
      length: 17.5,
      release_date: { date: '2019-01-01', precision: 'year' },
      polish_title: null,
      'ids:steam': null,
    },
  };

  it('shows the fetched value Revert brings back', () => {
    expect(fetchedText(locked, 'length')).toBe('17.5 hours');
    expect(fetchedText(locked, 'release_date')).toBe('2019');
    expect(fetchedText(locked, 'polish_title')).toBe('empty');
  });

  it('lists the ID sources edited by hand', () => {
    expect(lockedIdSources(locked)).toEqual(['steam']);
  });
});

describe('external IDs', () => {
  it('builds the PUT body and refuses blanks and repeats', () => {
    const rows = idRows(work);
    expect(idsBody(rows)).toEqual({ steam: '753640', rawg: 'outer-wilds' });
    expect(idsBody([...rows, { key: 9, source: 'wikidata', value: ' ' }])).toMatch(/needs/);
    expect(idsBody([...rows, { key: 9, source: 'steam', value: '1' }])).toMatch(/twice/);
  });

  it('reads the entry that owns a taken ID from a 409', () => {
    const conflict = new ApiError(409, 'taken', { message: 'taken', entry_id: 'e-2' });
    expect(takenBy(conflict)).toBe('e-2');
    expect(takenBy(new ApiError(422, 'bad', 'bad'))).toBeNull();
  });
});

describe('enrichSummary', () => {
  it('says what the job did', () => {
    expect(
      enrichSummary({
        enrichment: { updated: 1, counts: { 'refreshed from sources': 1, 'kept your edit': 2 } },
        cover: null,
      }),
    ).toBe('Updated from the sources; kept 2 edited fields.');
    expect(
      enrichSummary({
        enrichment: { updated: 0, counts: { 'sent to review': 1 } },
        cover: { message: 'new cover from steam (header)' },
      }),
    ).toBe('No sure match: see Import review; new cover from steam (header).');
  });
});
