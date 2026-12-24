import { describe, expect, it } from 'vitest';

import { lengthLabel, tierProgress } from './format.ts';
import { dragTransform, keyVote, nextCard, swipeDecision } from './gesture.ts';
import {
  allPlaced,
  dropTier,
  forSurvivors,
  inTier,
  place,
  tierDropId,
  TRAY_DROP,
  unplaced,
} from './tierPlacement.ts';

describe('swipe gesture', () => {
  it('decides on distance past 30 % of the card', () => {
    expect(swipeDecision({ dx: 100, dy: 5, ms: 800 }, 300)).toBe('yes');
    expect(swipeDecision({ dx: -100, dy: 5, ms: 800 }, 300)).toBe('no');
    expect(swipeDecision({ dx: 80, dy: 5, ms: 800 }, 300)).toBeNull();
  });

  it('decides on a fast flick of at least 40 px', () => {
    expect(swipeDecision({ dx: 50, dy: 0, ms: 60 }, 300)).toBe('yes');
    expect(swipeDecision({ dx: 30, dy: 0, ms: 10 }, 300)).toBeNull(); // too short
    expect(swipeDecision({ dx: 50, dy: 0, ms: 400 }, 300)).toBeNull(); // too slow
  });

  it('never decides a mostly vertical drag (scrolling)', () => {
    expect(swipeDecision({ dx: 150, dy: 200, ms: 100 }, 300)).toBeNull();
  });

  it('tilts at most 12 degrees', () => {
    expect(dragTransform(1000, 300)).toBe('translateX(1000px) rotate(12.0deg)');
    expect(dragTransform(-30, 300)).toBe('translateX(-30px) rotate(-2.0deg)');
  });

  it('shows the first card not voted on and maps the arrow keys', () => {
    const cards = [{ id: 'a' }, { id: 'b' }];
    expect(nextCard(cards, { a: 'yes' })).toEqual({ id: 'b' });
    expect(nextCard(cards, { a: 'yes', b: 'no' })).toBeNull();
    expect(keyVote('ArrowRight')).toBe('yes');
    expect(keyVote('ArrowLeft')).toBe('no');
    expect(keyVote('Enter')).toBeNull();
  });
});

describe('tier placement', () => {
  const survivors = ['a', 'b', 'c'];

  it('places, moves and takes out', () => {
    let placements = place({}, 'a', 'S');
    placements = place(placements, 'b', 'S');
    placements = place(placements, 'a', 'D');
    expect(inTier(survivors, placements, 'S')).toEqual(['b']);
    expect(unplaced(survivors, placements)).toEqual(['c']);
    expect(allPlaced(survivors, placements)).toBe(false);
    placements = place(placements, 'c', 'B');
    expect(allPlaced(survivors, placements)).toBe(true);
    expect(place(placements, 'c', null)).toEqual({ a: 'D', b: 'S' });
  });

  it('keeps only the survivors', () => {
    expect(forSurvivors(['a'], { a: 'S', z: 'A' })).toEqual({ a: 'S' });
    expect(allPlaced([], {})).toBe(false);
  });
});

describe('card text', () => {
  it('formats LENGTH in the MEDIUM unit', () => {
    expect(lengthLabel({ length: 12.25, length_unit: 'hours' })).toBe('12.3 h');
    expect(lengthLabel({ length: 320, length_unit: 'pages' })).toBe('320 pages');
    expect(lengthLabel({ length: 112, length_unit: 'minutes' })).toBe('1 h 52 min');
    expect(lengthLabel({ length: 45, length_unit: 'minutes' })).toBe('45 min');
    expect(lengthLabel({ length: null, length_unit: 'hours' })).toBeNull();
  });

  it('says how far the tiers are', () => {
    const progress = { swiped: 4, total: 4, tiers_placed: 1, tiers_total: 3, tiers_done: false };
    expect(tierProgress(progress)).toBe('1 / 3 placed');
    expect(tierProgress({ ...progress, tiers_done: true })).toBe('tiers done');
  });
});

describe('drop targets (dnd-kit, global observation 1)', () => {
  it('maps a tier row to its tier, the tray to null and anything else to nowhere', () => {
    expect(dropTier(tierDropId('A'))).toBe('A');
    expect(dropTier(tierDropId('D'))).toBe('D');
    expect(dropTier(TRAY_DROP)).toBeNull();
    expect(dropTier(null)).toBeUndefined();
    expect(dropTier('tier:X')).toBeUndefined();
  });
});
