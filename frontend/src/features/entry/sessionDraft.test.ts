import { describe, expect, it } from 'vitest';

import { makeSession } from './__fixtures__/entry.ts';
import { draftFromSession, newestFirst, parseProgress, sessionPatch } from './sessionDraft.ts';

describe('session draft', () => {
  it('sends nothing when nothing changed', () => {
    const session = makeSession();
    expect(sessionPatch(session, draftFromSession(session))).toBeNull();
  });

  it('sends only the changed fields, dates with their precision', () => {
    const session = makeSession();
    const draft = {
      ...draftFromSession(session),
      quality: 3.5,
      finish: { date: '2023-01-01', precision: 'year' as const },
      note: '  ',
    };
    expect(sessionPatch(session, draft)).toEqual({
      confirm_split: false,
      quality: 3.5,
      finish_date: '2023-01-01',
      finish_precision: 'year',
      note: null,
    });
  });

  it('clears the period and platform with null', () => {
    const session = makeSession();
    const draft = { ...draftFromSession(session), periodId: null, platformId: null };
    expect(sessionPatch(session, draft)).toEqual({
      confirm_split: false,
      period_id: null,
      platform_id: null,
    });
  });

  it('parses PROGRESS: empty = unknown, a comma decimal is fine, negatives are refused', () => {
    expect(parseProgress('')).toBeNull();
    expect(parseProgress(' 12,5 ')).toBe(12.5);
    expect(parseProgress('0')).toBe(0);
    expect(parseProgress('-1')).toBeUndefined();
    expect(parseProgress('abc')).toBeUndefined();
  });

  it('sends a changed PROGRESS, null to clear it, and nothing for an invalid one', () => {
    const session = makeSession({ progress: 10 });
    const base = draftFromSession(session);
    expect(base.progress).toBe('10');
    expect(sessionPatch(session, { ...base, progress: '12.5' })).toEqual({
      confirm_split: false,
      progress: 12.5,
    });
    expect(sessionPatch(session, { ...base, progress: '' })).toEqual({
      confirm_split: false,
      progress: null,
    });
    expect(sessionPatch(session, { ...base, progress: '-3' })).toBeNull();
  });

  it('orders sessions newest first', () => {
    const sessions = [makeSession({ id: 'a', sequence: 0 }), makeSession({ id: 'b', sequence: 1 })];
    expect(newestFirst(sessions).map((s) => s.id)).toEqual(['b', 'a']);
  });
});
