import { describe, expect, it } from 'vitest';

import { PLATFORMS, makeEntry, makePlatform } from './__fixtures__/entry.ts';
import { impliedFormat, platformsForEntry } from './platforms.ts';

describe('platforms per medium (round 4, S26 note 4)', () => {
  it("offers the entry its medium's platforms", () => {
    const game = makeEntry();
    const film = makeEntry({
      work: { ...game.work, medium: 'film' },
      sessions: game.sessions.map((session) => ({ ...session, platform_id: null })),
    });

    // Hardware is never an entry's platform (stage 31).
    expect(platformsForEntry(PLATFORMS, game).map((p) => p.name)).toEqual(['PC', 'Switch', 'GOG']);
    expect(platformsForEntry(PLATFORMS, film).map((p) => p.name)).toEqual(['Blu-ray']);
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
    const any = [...PLATFORMS, makePlatform({ id: 'pl-any', name: 'Other' })];

    expect(platformsForEntry(PLATFORMS, owned).map((p) => p.name)).toContain('Blu-ray');
    expect(platformsForEntry(any, game).map((p) => p.name)).toContain('Other');
  });

  it('reads the format a platform implies', () => {
    expect(impliedFormat(PLATFORMS, 'pl-bluray')).toBe('physical');
    expect(impliedFormat(PLATFORMS, 'pl-pc')).toBeNull();
    expect(impliedFormat(PLATFORMS, 'missing')).toBeNull();
  });
});
