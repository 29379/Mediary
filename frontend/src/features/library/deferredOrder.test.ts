import { describe, expect, it } from 'vitest';

import type { LibraryItem, LibraryOut } from '../../shared/api/client.ts';
import { makeItem } from './__fixtures__/library.ts';
import { deferOrder, movedHint } from './deferredOrder.ts';

const [A, B, C, D, E] = ['A', 'B', 'C', 'D', 'E'].map((title) => makeItem({ title })) as [
  LibraryItem,
  LibraryItem,
  LibraryItem,
  LibraryItem,
  LibraryItem,
];

function library(groups: Record<string, readonly LibraryItem[]>): LibraryOut {
  const list = Object.entries(groups).map(([key, items]) => ({
    key,
    label: key,
    count: items.length,
    items: [...items],
  }));
  return {
    medium: 'game',
    policy_id: null,
    policy_name: 'Library order',
    total: list.reduce((sum, group) => sum + group.count, 0),
    groups: list,
  };
}

function layout(result: LibraryOut): Record<string, string> {
  return Object.fromEntries(
    result.groups.map((group) => [
      `${group.key} (${String(group.count)})`,
      group.items.map((item) => item.title).join(''),
    ]),
  );
}

const BEFORE = library({ in_progress: [E], backlog: [A, B, C, D] });

describe('deferOrder', () => {
  it('shows the server order when nothing is held', () => {
    const next = library({ backlog: [B, A] });
    expect(deferOrder(BEFORE, next, new Set()).library).toBe(next);
    expect(deferOrder(null, next, new Set([A.entry_id])).library).toBe(next);
  });

  it('keeps an edited row in place with fresh cells, and counts it as moved', () => {
    const edited = { ...B, priority: 9 };
    const next = library({ in_progress: [E], backlog: [A, C, D, edited] });
    const { library: shown, moved } = deferOrder(BEFORE, next, new Set([B.entry_id]));
    expect(layout(shown)).toEqual({ 'in_progress (1)': 'E', 'backlog (4)': 'ABCD' });
    expect(shown.groups[1]?.items[1]?.priority).toBe(9);
    expect([...moved]).toEqual([[B.entry_id, null]]);
  });

  it('keeps a row whose status changed in its old group, with the server counts', () => {
    const finished = { ...C, status: 'finished' as const };
    const next = library({ in_progress: [E], backlog: [A, B, D], finished: [finished] });
    const { library: shown, moved } = deferOrder(BEFORE, next, new Set([C.entry_id]));
    expect(layout(shown)).toEqual({
      'in_progress (1)': 'E',
      'backlog (3)': 'ABCD',
      'finished (1)': '',
    });
    expect(shown.groups[1]?.items[2]?.status).toBe('finished');
    // Round 4 (S26.1): the held row says which group Re-sort moves it to.
    expect([...moved]).toEqual([[C.entry_id, 'finished']]);
    expect(movedHint('finished')).toBe('Edited: moves to finished on Re-sort');
  });

  it('keeps a group the edit emptied, with a zero count', () => {
    const paused = { ...E, status: 'paused' as const };
    const next = library({ paused: [paused], backlog: [A, B, C, D] });
    const { library: shown } = deferOrder(BEFORE, next, new Set([E.entry_id]));
    expect(layout(shown)).toEqual({
      'in_progress (0)': 'E',
      'paused (1)': '',
      'backlog (4)': 'ABCD',
    });
  });

  it('does not count a held row that the server leaves where it is', () => {
    const next = library({ in_progress: [E], backlog: [A, B, C, D] });
    const { library: shown, moved } = deferOrder(BEFORE, next, new Set([B.entry_id]));
    expect(layout(shown)).toEqual({ 'in_progress (1)': 'E', 'backlog (4)': 'ABCD' });
    expect(moved.size).toBe(0);
  });

  it('counts only the held rows really out of place when several share a group (K.20)', () => {
    // A was edited and sorts last now; C was edited too but the server keeps it after B.
    const next = library({ in_progress: [E], backlog: [B, C, D, A] });
    const { library: shown, moved } = deferOrder(BEFORE, next, new Set([A.entry_id, C.entry_id]));
    expect(layout(shown)).toEqual({ 'in_progress (1)': 'E', 'backlog (4)': 'ABCD' });
    expect([...moved.keys()]).toEqual([A.entry_id]);
  });

  it('lets the other rows follow the server, and drops a held row that is gone', () => {
    const F = makeItem({ title: 'F' });
    const next = library({ in_progress: [E], backlog: [F, D, C, A] });
    const { library: shown, moved } = deferOrder(BEFORE, next, new Set([A.entry_id, B.entry_id]));
    // A stays first (nothing before it), B is deleted; the rest is the server's order.
    expect(layout(shown)).toEqual({ 'in_progress (1)': 'E', 'backlog (4)': 'AFDC' });
    expect([...moved.keys()]).toEqual([A.entry_id]);
  });

  it('applies the server order once the rows are let go (Re-sort)', () => {
    const next = library({ in_progress: [E], backlog: [A, C, D, B] });
    const held = deferOrder(BEFORE, next, new Set([B.entry_id]));
    expect(layout(held.library)['backlog (4)']).toBe('ABCD');
    const resorted = deferOrder(null, next, new Set());
    expect(layout(resorted.library)['backlog (4)']).toBe('ACDB');
    expect(resorted.moved.size).toBe(0);
  });
});
