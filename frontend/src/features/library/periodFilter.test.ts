import { describe, expect, it } from 'vitest';

import type { PeriodOut } from '../../shared/api/client.ts';
import {
  PERIOD_FILTER_KEY,
  effectivePeriod,
  newestFirst,
  readPeriodChoice,
  storePeriodChoice,
} from './periodFilter.ts';

function period(id: string, start: string | null, end: string | null = null): PeriodOut {
  return { id, name: id, kind: 'yearly', start_date: start, end_date: end };
}

const CHILDHOOD = period('Childhood', null, '2015-12-31');
const BUCKET = period('2016-2021', '2016-01-01', '2021-12-31');
const Y2022 = period('2022', '2022-01-01', '2022-12-31');
const Y2023 = period('2023', '2023-01-01', '2023-12-31');

describe('periodFilter', () => {
  it('lists the newest PERIOD first and the undated bucket last', () => {
    expect(newestFirst([CHILDHOOD, BUCKET, Y2022, Y2023]).map((p) => p.id)).toEqual([
      '2023',
      '2022',
      '2016-2021',
      'Childhood',
    ]);
  });

  it('sends the stored PERIOD only once the list proves it exists', () => {
    expect(effectivePeriod(null, undefined, false)).toBeNull();
    expect(effectivePeriod('2023', undefined, false)).toBeUndefined();
    expect(effectivePeriod('2023', [Y2022, Y2023], false)).toBe('2023');
    expect(effectivePeriod('2024', [Y2022, Y2023], false)).toBeNull(); // pruned → All
    expect(effectivePeriod('2023', undefined, true)).toBeNull(); // list failed → All
  });

  it('remembers the choice in localStorage; none means All periods', () => {
    expect(readPeriodChoice()).toBeNull();
    storePeriodChoice('2023');
    expect(window.localStorage.getItem(PERIOD_FILTER_KEY)).toBe('2023');
    expect(readPeriodChoice()).toBe('2023');
    storePeriodChoice(null);
    expect(readPeriodChoice()).toBeNull();
  });
});
