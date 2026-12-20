import { describe, expect, it } from 'vitest';

import type { CopyOut, CoverOut } from '../../shared/api/client.ts';
import { makeEntry, makeSession } from './__fixtures__/entry.ts';
import { deleteConsequences } from './deleteEntry.ts';

describe('deleteConsequences', () => {
  it('lists only what the entry has, plus tier-list places', () => {
    expect(deleteConsequences(makeEntry({ sessions: [makeSession({ note: null })] }))).toEqual([
      '1 session',
      'its places in tier lists and rankings',
    ]);
  });

  it('counts sessions, notes, copies, covers and hall-of-fame places', () => {
    const entry = makeEntry({
      sessions: [makeSession({ id: 'a', note: 'x' }), makeSession({ id: 'b', note: null })],
      copies: [{ id: 'c' } as CopyOut],
      covers: [{ id: 'k1' } as CoverOut, { id: 'k2' } as CoverOut],
      hof: {
        all_time: true,
        all_time_position: 0,
        period_favourites: [{ period_id: 'p', period_name: '2023', session_id: 'a' }],
      },
    });
    expect(deleteConsequences(entry)).toEqual([
      '2 sessions (1 thoughts note)',
      '1 copy',
      '2 covers',
      'its place on the 🏆 all-time list',
      'its ❤️ favourite places (2023)',
      'its places in tier lists and rankings',
    ]);
  });
});
