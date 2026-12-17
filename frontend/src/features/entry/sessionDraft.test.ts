import { describe, expect, it } from 'vitest';

import { makeSession } from './__fixtures__/entry.ts';
import { draftFromSession, newestFirst, sessionPatch } from './sessionDraft.ts';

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

  it('orders sessions newest first', () => {
    const sessions = [makeSession({ id: 'a', sequence: 0 }), makeSession({ id: 'b', sequence: 1 })];
    expect(newestFirst(sessions).map((s) => s.id)).toEqual(['b', 'a']);
  });
});
