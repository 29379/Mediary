import { describe, expect, it } from 'vitest';

import { POLICY, libraryItem, makeItem } from './__fixtures__/library.ts';
import {
  draftFromPolicy,
  draftProblems,
  draftReducer,
  groupLabelFor,
  isDirty,
  newRuleKey,
  previewBreakdown,
  previewItem,
  usesRating,
  type DraftAction,
  type PolicyDraft,
} from './policyEditor.ts';

function apply(draft: PolicyDraft, ...actions: DraftAction[]): PolicyDraft {
  return actions.reduce(draftReducer, draft);
}

const base = draftFromPolicy(POLICY);

describe('rating sort (round 4, S30)', () => {
  it("knows when a policy sorts by rating, in its own keys or a group's", () => {
    expect(usesRating(POLICY.config)).toBe(false);
    const grouped = {
      ...POLICY.config,
      groups: [
        { key: 'done', label: 'Done', sort: [{ key: 'rating' as const, descending: true }] },
      ],
    };
    expect(usesRating(grouped)).toBe(true);
    expect(usesRating({ ...POLICY.config, sort: [{ key: 'rating', descending: true }] })).toBe(
      true,
    );
  });

  it("keeps a group's own sort and the slider when a rule is edited", () => {
    const draft: PolicyDraft = {
      name: 'Library order',
      config: {
        ...POLICY.config,
        groups: [{ key: 'done', label: 'Done', sort: [{ key: 'hof', descending: false }] }],
        quality_share: 0.3,
      },
    };
    const edited = apply(draft, { type: 'updateRule', index: 0, patch: { label: 'Finished' } });
    expect(edited.config.groups[0]?.sort).toEqual([{ key: 'hof', descending: false }]);
    expect(edited.config.quality_share).toBe(0.3);
  });
});

describe('policy editor state', () => {
  it('adds, edits, moves and removes group rules', () => {
    const draft = apply(
      base,
      { type: 'addRule' },
      { type: 'updateRule', index: 3, patch: { label: 'Pinned', pinned: true } },
      { type: 'moveRule', from: 3, to: 0 },
      { type: 'removeRule', index: 2 },
    );
    expect(draft.config.groups.map((rule) => [rule.key, rule.label])).toEqual([
      ['group_4', 'Pinned'],
      ['all_time', '🏆 All-time'],
      ['unreleased', 'Unreleased'],
    ]);
    expect(draft.config.groups[0]?.pinned).toBe(true);
    expect(base.config.groups).toHaveLength(3);
  });

  it('ignores moves out of range', () => {
    expect(apply(base, { type: 'moveRule', from: 0, to: 9 })).toEqual(base);
  });

  it('picks rule keys nobody uses', () => {
    expect(
      newRuleKey([
        { key: 'group_2', label: 'a' },
        { key: 'x', label: 'b' },
      ]),
    ).toBe('group_3');
  });

  it('edits sort keys without repeating a field', () => {
    const draft = apply(
      base,
      { type: 'addSortKey' },
      { type: 'updateSortKey', index: 1, patch: { descending: true } },
      { type: 'moveSortKey', from: 1, to: 0 },
    );
    expect(draft.config.sort).toEqual([
      { key: 'quality', descending: true },
      { key: 'score', descending: false },
    ]);
    expect(apply(draft, { type: 'removeSortKey', index: 0 }).config.sort).toEqual([
      { key: 'score', descending: false },
    ]);
  });

  it('tracks unsaved changes, ignoring how unset conditions are spelled', () => {
    expect(isDirty(base, POLICY)).toBe(false);
    const sparse: PolicyDraft = {
      ...base,
      config: {
        ...base.config,
        groups: base.config.groups.map(({ key, label, hof_tier, status, unreleased }) => ({
          key,
          label,
          ...(hof_tier ? { hof_tier } : {}),
          ...(status ? { status } : {}),
          ...(unreleased === null ? {} : { unreleased }),
        })),
      },
    };
    expect(isDirty(sparse, POLICY)).toBe(false);
    expect(isDirty(apply(base, { type: 'setWeight', key: 'owned', value: 2 }), POLICY)).toBe(true);
    expect(isDirty(apply(base, { type: 'rename', name: 'Mine' }), POLICY)).toBe(true);
  });

  it('lists what blocks saving', () => {
    expect(draftProblems(base)).toEqual([]);
    const broken = apply(
      base,
      { type: 'rename', name: ' ' },
      { type: 'updateRule', index: 0, patch: { label: '' } },
      { type: 'updateRule', index: 1, patch: { key: 'other' } },
    );
    expect(draftProblems(broken)).toEqual([
      'The policy needs a name.',
      'Every group needs a label.',
      'Group keys must be unique.',
    ]);
  });

  it('previews the score with new weights', () => {
    const item = libraryItem('Mystery Game');
    const preview = previewBreakdown(item.breakdown, { length: 0.5, priority: 1, owned: 3 });
    expect(preview).toMatchObject({ length_term: 6, priority_term: 10, owned_term: 0, total: 16 });
    const owned = previewBreakdown(
      { ...item.breakdown, owned: true },
      { length: 0, priority: 0, owned: 3 },
    );
    expect(owned.total).toBe(-3);
  });

  it('finds the group an item would land in', () => {
    const rules = base.config.groups;
    expect(groupLabelFor(makeItem({ all_time: true, status: 'finished' }), rules)).toBe(
      '🏆 All-time',
    );
    expect(groupLabelFor(makeItem({ status: 'backlog' }), rules)).toBe('Backlog');
    expect(groupLabelFor(makeItem({ status: 'backlog', unreleased: true }), rules)).toBe(
      'Unreleased',
    );
    expect(groupLabelFor(makeItem({ status: 'dropped' }), rules)).toBe('Other');
    const pinnedRule = [{ key: 'p', label: 'Pinned', pinned: true }];
    expect(groupLabelFor(makeItem({ pin_position: 0 }), pinnedRule)).toBe('Pinned');
    expect(groupLabelFor(makeItem(), pinnedRule)).toBe('Other');
  });
});

describe('previewItem (S12.6)', () => {
  const won = makeItem({ title: 'Outer Wilds', status: 'finished' });
  const dropped = makeItem({ title: 'Dropped one', status: 'dropped' });
  const backlogA = makeItem({ title: 'Backlog A', status: 'backlog' });
  const backlogB = makeItem({ title: 'Backlog B', status: 'backlog' });
  const groups = [{ items: [won] }, { items: [dropped] }, { items: [backlogA, backlogB] }];

  it('shows nothing until a row is ticked, and nothing again once it is unticked', () => {
    expect(previewItem(groups, [])).toBeNull();
    expect(previewItem(groups, [won.entry_id])?.title).toBe('Outer Wilds');
    expect(previewItem(groups, [])).toBeNull();
  });

  it('switches between groups: the most recently ticked row wins', () => {
    expect(previewItem(groups, [won.entry_id, dropped.entry_id])?.title).toBe('Dropped one');
  });

  it('prefers backlog rows, then the most recently ticked among them', () => {
    expect(previewItem(groups, [backlogA.entry_id, won.entry_id])?.title).toBe('Backlog A');
    expect(
      previewItem(groups, [backlogA.entry_id, backlogB.entry_id, dropped.entry_id])?.title,
    ).toBe('Backlog B');
  });

  it('ignores ticks of rows no longer in the library', () => {
    expect(previewItem(groups, ['gone', won.entry_id])?.title).toBe('Outer Wilds');
    expect(previewItem(groups, ['gone'])).toBeNull();
  });
});
