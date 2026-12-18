import { describe, expect, it } from 'vitest';

import {
  CELESTE,
  HADES,
  NOITA,
  OUTER,
  ranking,
  SEKIRO,
  TIER_A,
  TIER_B,
  TIER_S,
  TIERS,
  tierList,
  TRAY_TILES,
} from './__fixtures__/tierLists.ts';
import {
  applyDrop,
  containerDropId,
  containerKeys,
  dropMove,
  layoutOf,
  moveTile,
  RANKING_ROW,
  TRAY,
} from './layout.ts';
import { EMPTY_SCOPE, scopeDraftOf, scopeOf, toggleStatus } from './scope.ts';
import { draftError, labelInk, movedTierIds, tierPatch } from './tiers.ts';

describe('layout', () => {
  it('groups placements by tier in position order, the tray without placed tiles', () => {
    const list = tierList({
      placements: [...tierList().placements].reverse(),
    });
    const layout = layoutOf(list, [...TRAY_TILES, NOITA]);
    expect(layout).toEqual({
      [TIER_S]: [OUTER.entry_id, SEKIRO.entry_id],
      [TIER_A]: [NOITA.entry_id],
      [TIER_B]: [],
      [TRAY]: [CELESTE.entry_id, HADES.entry_id],
    });
    expect(containerKeys(ranking())).toEqual([RANKING_ROW, TRAY]);
    expect(layoutOf(ranking(), [])[RANKING_ROW]).toEqual([SEKIRO.entry_id, OUTER.entry_id]);
  });

  it('turns drops into moves', () => {
    const layout = layoutOf(tierList(), TRAY_TILES);
    // Over a tile in another tier: before it.
    expect(dropMove(layout, HADES.entry_id, NOITA.entry_id)).toEqual({
      entryId: HADES.entry_id,
      target: TIER_A,
      index: 0,
    });
    // Over an (empty) tier itself: at its end.
    expect(dropMove(layout, OUTER.entry_id, containerDropId(TIER_B))).toEqual({
      entryId: OUTER.entry_id,
      target: TIER_B,
      index: 0,
    });
    expect(dropMove(layout, HADES.entry_id, containerDropId(TIER_S))?.index).toBe(2);
    // Within a tier: the place of the tile it is dropped on.
    expect(dropMove(layout, OUTER.entry_id, SEKIRO.entry_id)).toEqual({
      entryId: OUTER.entry_id,
      target: TIER_S,
      index: 1,
    });
    // Onto the tray: off the list.
    expect(dropMove(layout, NOITA.entry_id, containerDropId(TRAY))?.target).toBe(TRAY);
    // No change: dropped on itself, nowhere, or inside the tray.
    expect(dropMove(layout, OUTER.entry_id, OUTER.entry_id)).toBeNull();
    expect(dropMove(layout, OUTER.entry_id, null)).toBeNull();
    expect(dropMove(layout, HADES.entry_id, CELESTE.entry_id)).toBeNull();
    expect(dropMove(layout, 'unknown', TIER_S)).toBeNull();
  });

  it('moves a tile and keeps the others in order', () => {
    const layout = layoutOf(tierList(), TRAY_TILES);
    const moved = moveTile(layout, { entryId: SEKIRO.entry_id, target: TIER_A, index: 0 });
    expect(moved[TIER_S]).toEqual([OUTER.entry_id]);
    expect(moved[TIER_A]).toEqual([SEKIRO.entry_id, NOITA.entry_id]);
    const clamped = moveTile(layout, { entryId: HADES.entry_id, target: TIER_S, index: 99 });
    expect(clamped[TIER_S]).toEqual([OUTER.entry_id, SEKIRO.entry_id, HADES.entry_id]);
    expect(clamped[TRAY]).toEqual([CELESTE.entry_id]);
  });

  it('applies a drop to the list with dense positions', () => {
    const fromTray = applyDrop(tierList(), TRAY_TILES, {
      entryId: HADES.entry_id,
      target: TIER_S,
      index: 1,
    });
    expect(
      fromTray.placements.filter((p) => p.tier_id === TIER_S).map((p) => [p.title, p.position]),
    ).toEqual([
      ['Outer Wilds', 0],
      ['Hades', 1],
      ['Sekiro', 2],
    ]);
    const off = applyDrop(tierList(), TRAY_TILES, {
      entryId: OUTER.entry_id,
      target: TRAY,
      index: 0,
    });
    expect(off.placements.map((p) => [p.title, p.position])).toEqual([
      ['Sekiro', 0],
      ['Noita', 0],
    ]);
    const ranked = applyDrop(ranking(), TRAY_TILES, {
      entryId: CELESTE.entry_id,
      target: RANKING_ROW,
      index: 0,
    });
    expect(ranked.placements.map((p) => [p.title, p.tier_id, p.position])).toEqual([
      ['Celeste', null, 0],
      ['Sekiro', null, 1],
      ['Outer Wilds', null, 2],
    ]);
  });
});

describe('tier editing', () => {
  it('patches only what changed', () => {
    const [tier] = TIERS;
    if (!tier) throw new Error('fixture has no tiers');
    expect(tierPatch(tier, { label: ' S ', colour: '#FF7F7F' })).toBeNull();
    expect(tierPatch(tier, { label: 'S+', colour: '#ff7f7f' })).toEqual({ label: 'S+' });
    expect(tierPatch(tier, { label: 'S', colour: '#00AA00' })).toEqual({ colour: '#00aa00' });
  });

  it('validates drafts', () => {
    expect(draftError({ label: '  ', colour: '#000000' })).toMatch(/label/);
    expect(draftError({ label: 'X', colour: 'red' })).toMatch(/colour/);
    expect(draftError({ label: 'X', colour: '#abcdef' })).toBeNull();
  });

  it('reorders tier ids', () => {
    expect(movedTierIds(TIERS, 2, 0)).toEqual([TIER_B, TIER_S, TIER_A]);
    expect(movedTierIds([...TIERS].reverse(), 0, 1)).toEqual([TIER_A, TIER_S, TIER_B]);
    expect(movedTierIds(TIERS, 0, 5)).toEqual([TIER_S, TIER_A, TIER_B]);
  });

  it('picks a readable label ink', () => {
    expect(labelInk('#ffdf7f')).toBe('#000000');
    expect(labelInk('#1b2a4a')).toBe('#ffffff');
  });
});

describe('scope form', () => {
  it('round-trips a scope and validates years', () => {
    const scope = tierList().scope;
    const draft = scopeDraftOf(scope);
    expect(draft).toEqual({ statuses: ['finished'], periodId: '', yearFrom: '2015', yearTo: '' });
    expect(scopeOf(draft)).toEqual({
      scope: {
        statuses: ['finished'],
        period_id: null,
        release_year_from: 2015,
        release_year_to: null,
      },
    });
    expect(scopeOf({ ...EMPTY_SCOPE, yearFrom: '2020', yearTo: '2010' })).toEqual({
      error: 'The first release year is after the last.',
    });
    expect(scopeOf({ ...EMPTY_SCOPE, yearFrom: '20x0' })).toHaveProperty('error');
    expect(toggleStatus(['finished'], 'dropped')).toEqual(['finished', 'dropped']);
    expect(toggleStatus(['finished', 'dropped'], 'finished')).toEqual(['dropped']);
  });
});
