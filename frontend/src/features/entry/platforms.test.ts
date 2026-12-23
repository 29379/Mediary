import { describe, expect, it } from 'vitest';

import { PLATFORMS, makeEntry, makePlatform } from './__fixtures__/entry.ts';
import { ownPlatforms, platformLabel, platformsForEntry } from './platforms.ts';

describe('platforms per medium (round 4, S26 note 4)', () => {
  it("offers the entry its medium's platforms", () => {
    const game = makeEntry();
    const film = makeEntry({
      work: { ...game.work, medium: 'film' },
      sessions: game.sessions.map((session) => ({ ...session, platform_id: null })),
    });

    // Hardware is never an entry's platform (stage 31).
    expect(platformsForEntry(PLATFORMS, game).map((p) => p.name)).toEqual([
      'Any platform',
      'PC',
      'Switch',
      'GOG',
    ]);
    expect(platformsForEntry(PLATFORMS, film).map((p) => p.name)).toEqual([
      'Any platform',
      'Blu-ray',
    ]);
  });

  it('keeps a platform the entry already uses, and one for any medium', () => {
    const game = makeEntry();
    const owned = {
      ...game,
      copies: [
        {
          id: 'c-1',
          platform_id: 'pl-bluray',
          platform_name: 'Blu-ray',
          format: 'physical' as const,
        },
      ],
    };
    const any = [...PLATFORMS, makePlatform({ id: 'pl-other', name: 'Other' })];

    expect(platformsForEntry(PLATFORMS, owned).map((p) => p.name)).toContain('Blu-ray');
    expect(platformsForEntry(any, game).map((p) => p.name)).toContain('Other');
  });

  it('labels a platform with its format; Either is for want lines only (23/12/2026)', () => {
    const byId = (id: string) =>
      PLATFORMS.find((p) => p.id === id) ?? makePlatform({ id, name: id });
    expect(platformLabel(byId('pl-pc'))).toBe('PC (Physical)');
    expect(platformLabel(byId('pl-bluray'))).toBe('Blu-ray (Physical)');
    expect(platformLabel(byId('pl-any'))).toBe('Either');
    expect(ownPlatforms(PLATFORMS).map((p) => p.name)).not.toContain('Any platform');
    expect(ownPlatforms(PLATFORMS, ['pl-any']).map((p) => p.name)).toContain('Any platform');
  });
});
