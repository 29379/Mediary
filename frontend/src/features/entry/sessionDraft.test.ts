import { describe, expect, it } from 'vitest';

import { makeSession } from './__fixtures__/entry.ts';
import type { PreciseDate } from './dates.ts';
import {
  datesInOrder,
  draftFromSession,
  isDated,
  periodIsPickable,
  newestFirst,
  parseProgress,
  sessionPatch,
} from './sessionDraft.ts';

const UNDATED = {
  start_date: null,
  start_precision: 'unknown',
  finish_date: null,
  finish_precision: 'unknown',
} as const;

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
    const session = makeSession(UNDATED);
    const draft = { ...draftFromSession(session), periodId: null, platformId: null };
    expect(sessionPatch(session, draft)).toEqual({
      confirm_split: false,
      period_id: null,
      platform_id: null,
    });
  });

  it('never sends a hand-picked period for a dated session (round 3: it follows the dates)', () => {
    const session = makeSession(UNDATED);
    const undated = draftFromSession(session);
    expect(isDated(undated)).toBe(false);
    const dated = {
      ...undated,
      periodId: 'another-period',
      start: { date: '2025-11-01', precision: 'month' as const },
    };
    expect(isDated(dated)).toBe(true);
    expect(sessionPatch(session, dated)).toEqual({
      confirm_split: false,
      start_date: '2025-11-01',
      start_precision: 'month',
    });
    expect(isDated({ ...undated, finish: { date: null, precision: 'unknown' } })).toBe(false);
  });

  it('never sends a period for a Backlog session (stage 30: it has none)', () => {
    const session = makeSession({ ...UNDATED, status: 'finished' });
    const draft = { ...draftFromSession(session), status: 'backlog' as const, periodId: null };
    expect(periodIsPickable(draft)).toBe(false);
    expect(sessionPatch(session, draft)).toEqual({ confirm_split: false, status: 'backlog' });
    expect(periodIsPickable({ ...draft, status: 'paused' })).toBe(true);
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

describe('datesInOrder (stage 51)', () => {
  const draft = (
    start: string | null,
    startPrecision: PreciseDate['precision'],
    finish: string | null,
    finishPrecision: PreciseDate['precision'],
  ) => ({
    start: { date: start, precision: startPrecision },
    finish: { date: finish, precision: finishPrecision },
  });

  it('refuses a finish before the start', () => {
    expect(datesInOrder(draft('2026-03-10', 'day', '2026-03-09', 'day'))).toBe(false);
    expect(datesInOrder(draft('2026-05-01', 'month', '2026-04-01', 'month'))).toBe(false);
  });

  it('compares at the coarser precision and lets unknown dates pass', () => {
    expect(datesInOrder(draft('2026-12-01', 'month', '2026-01-01', 'year'))).toBe(true);
    expect(datesInOrder(draft('2026-03-10', 'day', '2026-03-01', 'month'))).toBe(true);
    expect(datesInOrder(draft('2026-03-10', 'day', null, 'unknown'))).toBe(true);
    expect(datesInOrder(draft('2027-01-01', 'year', '2026-01-01', 'unknown'))).toBe(true);
    expect(datesInOrder(draft('2026-03-10', 'day', '2026-03-10', 'day'))).toBe(true);
  });
});
