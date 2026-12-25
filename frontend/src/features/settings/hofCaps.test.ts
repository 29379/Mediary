import { describe, expect, it } from 'vitest';

import { capExample, periodCap, ruleError, slotsTitle } from './hofCaps.ts';

const RULE = { period_step: 4, period_min: 1, period_max: 10 };

describe('periodCap (stage 45)', () => {
  it('matches the server rule', () => {
    expect([0, 3, 4, 5, 16, 37, 50].map((n) => periodCap(n, RULE))).toEqual([
      1, 1, 1, 2, 4, 10, 10,
    ]);
    expect(periodCap(8, { ...RULE, period_min: 3 })).toBe(3);
  });

  it('writes the example and the title', () => {
    expect(capExample(16, RULE)).toBe('16 played → 4 slots');
    expect(capExample(3, RULE, 'watched')).toBe('3 watched → 1 slot');
    expect(slotsTitle(16, 4)).toBe('16 played → 4 slots');
  });

  it('validates like the server', () => {
    expect(ruleError({ all_time: 10, ...RULE })).toBeNull();
    expect(ruleError({ all_time: 10, ...RULE, period_step: 0 })).toMatch(/at least 1/);
    expect(ruleError({ all_time: 10, ...RULE, period_min: 5, period_max: 4 })).toMatch(/minimum/);
  });
});
