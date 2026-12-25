import { describe, expect, it } from 'vitest';

import { parseShare, readShare, shareLabel, shareStorageKey } from './topShare.ts';

describe('top-by-year share (stage 45)', () => {
  it('keeps stored values on the 0.1 grid and falls back to 0.5', () => {
    expect(parseShare('0.7')).toBe(0.7);
    expect(parseShare('0.74')).toBe(0.7);
    expect(parseShare('0')).toBe(0);
    expect(parseShare('1')).toBe(1);
    expect([parseShare(null), parseShare(''), parseShare('x'), parseShare('1.5')]).toEqual([
      0.5, 0.5, 0.5, 0.5,
    ]);
  });

  it('reads the share of one medium', () => {
    window.localStorage.setItem(shareStorageKey('album'), '0.2');
    expect(readShare('album')).toBe(0.2);
    expect(readShare('book')).toBe(0.5);
  });

  it('labels both weights', () => {
    expect(shareLabel(0.3)).toBe('Quality 30 % · Enjoyment 70 %');
  });
});
