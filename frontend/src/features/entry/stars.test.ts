import { describe, expect, it } from 'vitest';

import { STAR_VALUES, clampStars, pickStars, starFill, stepStars } from './stars.ts';

describe('half-star maths', () => {
  it('offers 0.5 to 5 in half steps', () => {
    expect(STAR_VALUES).toEqual([0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5]);
  });

  it('fills stars full, half or empty', () => {
    expect([0, 1, 2, 3, 4].map((i) => starFill(2.5, i))).toEqual([
      'full',
      'full',
      'half',
      'empty',
      'empty',
    ]);
    expect(starFill(null, 0)).toBe('empty');
    expect(starFill(5, 4)).toBe('full');
  });

  it('steps by half a star within the range', () => {
    expect(stepStars(null, 1)).toBe(0.5);
    expect(stepStars(null, -1)).toBeNull();
    expect(stepStars(0.5, -1)).toBeNull();
    expect(stepStars(3, 1)).toBe(3.5);
    expect(stepStars(5, 1)).toBe(5);
  });

  it('clamps and rounds to half stars', () => {
    expect(clampStars(3.3)).toBe(3.5);
    expect(clampStars(0)).toBe(0.5);
    expect(clampStars(9)).toBe(5);
  });

  it('clears when the chosen value is picked again', () => {
    expect(pickStars(3, 3)).toBeNull();
    expect(pickStars(3, 3.5)).toBe(3.5);
  });
});
