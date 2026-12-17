import { describe, expect, it } from 'vitest';

import { LIBRARY, makeItem } from './__fixtures__/library.ts';
import { applyPinOrder, pinnedIds, reorderPins } from './pins.ts';

describe('pins', () => {
  it('reorders pinned ids by a drag, or reports no move', () => {
    expect(reorderPins(['a', 'b', 'c'], 'c', 'a')).toEqual(['c', 'a', 'b']);
    expect(reorderPins(['a', 'b', 'c'], 'a', 'b')).toEqual(['b', 'a', 'c']);
    expect(reorderPins(['a', 'b'], 'a', 'a')).toBeNull();
    expect(reorderPins(['a', 'b'], 'a', 'x')).toBeNull();
  });

  it('puts the pinned rows of one group in the new order', () => {
    const first = makeItem({ title: 'First', pin_position: 0 });
    const second = makeItem({ title: 'Second', pin_position: 1 });
    const loose = makeItem({ title: 'Loose' });
    const library = {
      ...LIBRARY,
      groups: [{ key: 'backlog', label: 'Backlog', count: 3, items: [first, second, loose] }],
    };
    const group = library.groups[0];
    expect(group && pinnedIds(group)).toEqual([first.entry_id, second.entry_id]);

    const next = applyPinOrder(library, 'backlog', [second.entry_id, first.entry_id]);
    expect(next.groups[0]?.items.map((item) => [item.title, item.pin_position])).toEqual([
      ['Second', 0],
      ['First', 1],
      ['Loose', null],
    ]);
    expect(applyPinOrder(library, 'other', [second.entry_id]).groups).toEqual(library.groups);
  });
});
