import { describe, expect, it } from 'vitest';

import {
  changePrecision,
  formatPreciseDate,
  fromInputValue,
  toInputValue,
  truncateDate,
} from './dates.ts';

describe('precise dates', () => {
  it('truncates to the precision the API stores', () => {
    expect(truncateDate('2023-03-12', 'day')).toBe('2023-03-12');
    expect(truncateDate('2023-03-12', 'month')).toBe('2023-03-01');
    expect(truncateDate('2023-03-12', 'year')).toBe('2023-01-01');
    expect(truncateDate('2023-03-12', 'unknown')).toBeNull();
  });

  it('keeps what is known when the precision changes', () => {
    expect(changePrecision({ date: '2023-03-12', precision: 'day' }, 'month')).toEqual({
      date: '2023-03-01',
      precision: 'month',
    });
    expect(changePrecision({ date: null, precision: 'unknown' }, 'day')).toEqual({
      date: null,
      precision: 'day',
    });
  });

  it('maps to and from each input type', () => {
    expect(toInputValue({ date: '2023-03-01', precision: 'month' })).toBe('2023-03');
    expect(toInputValue({ date: '2023-01-01', precision: 'year' })).toBe('2023');
    expect(toInputValue({ date: null, precision: 'day' })).toBe('');
    expect(fromInputValue('2023-03-12', 'day')).toBe('2023-03-12');
    expect(fromInputValue('2023-03', 'month')).toBe('2023-03-01');
    expect(fromInputValue('2023', 'year')).toBe('2023-01-01');
    expect(fromInputValue('20', 'year')).toBeNull();
    expect(fromInputValue('', 'day')).toBeNull();
  });

  it('formats at the precision', () => {
    expect(formatPreciseDate({ date: '2023-03-05', precision: 'day' })).toBe('5 Mar 2023');
    expect(formatPreciseDate({ date: '2023-03-01', precision: 'month' })).toBe('Mar 2023');
    expect(formatPreciseDate({ date: '2023-01-01', precision: 'year' })).toBe('2023');
    expect(formatPreciseDate({ date: null, precision: 'unknown' })).toBeNull();
  });
});
