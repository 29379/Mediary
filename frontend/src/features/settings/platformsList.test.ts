import { describe, expect, it } from 'vitest';

import { PLATFORMS, makePlatform } from '../entry/__fixtures__/entry.ts';
import { deleteBlockedReason, groupByKind, toggleMedium, usageText } from './platformsList.ts';

describe('platforms list (stage 31)', () => {
  it('groups by kind in a fixed order, leaving empty kinds out', () => {
    expect(groupByKind(PLATFORMS).map((g) => [g.kind, g.items.map((p) => p.name)])).toEqual([
      ['platform', ['PC', 'Switch']],
      ['format', ['Blu-ray']],
      ['store', ['GOG']],
      ['hardware', ['DualSense']],
      ['any', ['Any platform']],
    ]);
  });

  it('says what uses a platform, and blocks deleting one in use', () => {
    const used = makePlatform({ id: 'x', name: 'PS5', copies: 1, sessions: 3, want_lines: 0 });
    expect(usageText(used)).toBe('1 copy, 3 sessions');
    expect(usageText(makePlatform({ id: 'y', name: 'Wii U', copies: 2, want_lines: 1 }))).toBe(
      '2 copies, 1 want line',
    );
    expect(deleteBlockedReason(used)).toMatch(/^In use \(1 copy, 3 sessions\)/);
    expect(deleteBlockedReason(makePlatform({ id: 'z', name: 'Unused' }))).toBeNull();
  });

  it('toggles a medium in the list', () => {
    const pc = makePlatform({ id: 'pc', name: 'PC', media: ['game'] });
    expect(toggleMedium(pc, 'film')).toEqual({ media: ['game', 'film'] });
    expect(toggleMedium(pc, 'game')).toEqual({ media: [] });
  });
});
