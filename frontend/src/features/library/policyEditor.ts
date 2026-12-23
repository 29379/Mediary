// Pure SORT POLICY editor state: a draft (name + config), its reducer and the live preview.
import type {
  GroupRule,
  LibraryItem,
  PolicyOut,
  ScoreBreakdown,
  ScoreWeights,
  SortField,
  SortKey,
  SortPolicyConfig,
} from '../../shared/api/client.ts';

export interface PolicyDraft {
  readonly name: string;
  readonly config: SortPolicyConfig;
}

export type DraftAction =
  | { readonly type: 'load'; readonly draft: PolicyDraft }
  | { readonly type: 'rename'; readonly name: string }
  | { readonly type: 'addRule' }
  | { readonly type: 'updateRule'; readonly index: number; readonly patch: Partial<GroupRule> }
  | { readonly type: 'removeRule'; readonly index: number }
  | { readonly type: 'moveRule'; readonly from: number; readonly to: number }
  | { readonly type: 'addSortKey' }
  | { readonly type: 'updateSortKey'; readonly index: number; readonly patch: Partial<SortKey> }
  | { readonly type: 'removeSortKey'; readonly index: number }
  | { readonly type: 'moveSortKey'; readonly from: number; readonly to: number }
  | { readonly type: 'setWeight'; readonly key: keyof ScoreWeights; readonly value: number }
  | { readonly type: 'setQualityShare'; readonly value: number };

/** The group key the engine reserves for unmatched items. */
export const OTHER_GROUP_KEY = 'other';

export const SORT_FIELD_LABELS: Record<SortField, string> = {
  score: 'Score',
  quality: 'Quality',
  enjoyment: 'Enjoyment',
  title: 'Title',
  release_year: 'Release year',
  finish_date: 'Finish date',
  added_date: 'Added date',
  priority: 'Priority',
  hof: 'Hall of fame (🏆, ❤️)',
  rating: 'Rating (quality / enjoyment)',
};

/** Whether the policy sorts anything by the RATING key, which the quality / enjoyment slider
 * tips (round 4, S30 notes). */
export function usesRating(config: SortPolicyConfig): boolean {
  const keys = [...config.sort, ...config.groups.flatMap((rule) => rule.sort ?? [])];
  return keys.some((key) => key.key === 'rating');
}

export interface WeightSlider {
  readonly key: keyof ScoreWeights;
  readonly label: string;
  readonly min: number;
  readonly max: number;
  readonly step: number;
}

/** Slider ranges for the score weights (README §5: defaults 0.05 / 1.5 / 0). */
export const WEIGHT_SLIDERS: readonly WeightSlider[] = [
  { key: 'length', label: 'Length (per hour)', min: 0, max: 0.5, step: 0.01 },
  { key: 'priority', label: 'Priority', min: 0, max: 5, step: 0.1 },
  { key: 'owned', label: 'Owned bonus', min: 0, max: 20, step: 0.5 },
];

export function draftFromPolicy(policy: PolicyOut): PolicyDraft {
  return { name: policy.name, config: policy.config };
}

function move<T>(list: readonly T[], from: number, to: number): readonly T[] {
  if (from < 0 || from >= list.length || to < 0 || to >= list.length || from === to) {
    return list;
  }
  const next = [...list];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item as T);
  return next;
}

function replaceAt<T>(list: readonly T[], index: number, patch: Partial<T>): readonly T[] {
  return list.map((value, i) => (i === index ? { ...value, ...patch } : value));
}

/** A key no other rule uses (and not the reserved `other`). */
export function newRuleKey(rules: readonly GroupRule[]): string {
  const taken = new Set(rules.map((rule) => rule.key));
  let n = rules.length + 1;
  while (taken.has(`group_${String(n)}`)) {
    n += 1;
  }
  return `group_${String(n)}`;
}

function withConfig(draft: PolicyDraft, config: Partial<SortPolicyConfig>): PolicyDraft {
  return { ...draft, config: { ...draft.config, ...config } };
}

export function draftReducer(draft: PolicyDraft, action: DraftAction): PolicyDraft {
  const { groups, sort, weights } = draft.config;
  switch (action.type) {
    case 'load':
      return action.draft;
    case 'rename':
      return { ...draft, name: action.name };
    case 'addRule': {
      const key = newRuleKey(groups);
      return withConfig(draft, { groups: [...groups, { key, label: 'New group' }] });
    }
    case 'updateRule':
      return withConfig(draft, { groups: [...replaceAt(groups, action.index, action.patch)] });
    case 'removeRule':
      return withConfig(draft, { groups: groups.filter((_, i) => i !== action.index) });
    case 'moveRule':
      return withConfig(draft, { groups: [...move(groups, action.from, action.to)] });
    case 'addSortKey': {
      const used = new Set(sort.map((key) => key.key));
      const free = (Object.keys(SORT_FIELD_LABELS) as SortField[]).find((key) => !used.has(key));
      return free
        ? withConfig(draft, { sort: [...sort, { key: free, descending: false }] })
        : draft;
    }
    case 'updateSortKey':
      return withConfig(draft, { sort: [...replaceAt(sort, action.index, action.patch)] });
    case 'removeSortKey':
      return withConfig(draft, { sort: sort.filter((_, i) => i !== action.index) });
    case 'moveSortKey':
      return withConfig(draft, { sort: [...move(sort, action.from, action.to)] });
    case 'setWeight':
      return withConfig(draft, { weights: { ...weights, [action.key]: action.value } });
    case 'setQualityShare':
      return withConfig(draft, { quality_share: action.value });
  }
}

/** A rule with every condition spelled out (unset = null), as the server returns it. */
function canonicalRule(rule: GroupRule): GroupRule {
  return {
    key: rule.key,
    label: rule.label,
    hof_tier: rule.hof_tier ?? null,
    status: rule.status ?? null,
    unreleased: rule.unreleased ?? null,
    pinned: rule.pinned ?? null,
    sort: rule.sort?.map((key) => ({ key: key.key, descending: key.descending })) ?? null,
  };
}

function canonical(draft: PolicyDraft): string {
  const { groups, sort, weights } = draft.config;
  return JSON.stringify({
    name: draft.name,
    groups: groups.map(canonicalRule),
    sort: sort.map((key) => ({ key: key.key, descending: key.descending })),
    weights: { length: weights.length, priority: weights.priority, owned: weights.owned },
    quality_share: draft.config.quality_share ?? 0.5,
  });
}

export function isDirty(draft: PolicyDraft, policy: PolicyOut | undefined): boolean {
  return policy === undefined || canonical(draft) !== canonical(draftFromPolicy(policy));
}

/** What would stop the server from accepting the draft; empty when it can be saved. */
export function draftProblems(draft: PolicyDraft): readonly string[] {
  const problems: string[] = [];
  if (draft.name.trim() === '') {
    problems.push('The policy needs a name.');
  }
  if (draft.config.groups.some((rule) => rule.label.trim() === '')) {
    problems.push('Every group needs a label.');
  }
  const keys = draft.config.groups.map((rule) => rule.key);
  if (new Set(keys).size !== keys.length || keys.includes(OTHER_GROUP_KEY)) {
    problems.push('Group keys must be unique.');
  }
  return problems;
}

/** The PRIORITY SCORE an item would get with other weights (same inputs as its breakdown). */
export function previewBreakdown(breakdown: ScoreBreakdown, weights: ScoreWeights): ScoreBreakdown {
  const lengthTerm = breakdown.est_hours * weights.length;
  const priorityTerm = breakdown.priority * weights.priority;
  const ownedTerm = breakdown.owned ? weights.owned : 0;
  return {
    ...breakdown,
    length_term: lengthTerm,
    priority_term: priorityTerm,
    owned_term: ownedTerm,
    total: lengthTerm + priorityTerm - ownedTerm,
  };
}

/** Whether every condition the rule sets holds for the item (README §5). */
export function ruleMatches(item: LibraryItem, rule: GroupRule): boolean {
  if (rule.hof_tier === 'all_time' && !item.all_time) {
    return false;
  }
  if (rule.hof_tier === 'period' && !item.period_favourite) {
    return false;
  }
  if (rule.status && !rule.status.includes(item.status)) {
    return false;
  }
  if (rule.unreleased !== undefined && rule.unreleased !== null) {
    if (rule.unreleased !== item.unreleased) {
      return false;
    }
  }
  if (rule.pinned !== undefined && rule.pinned !== null) {
    if (rule.pinned !== (item.pin_position !== null)) {
      return false;
    }
  }
  return true;
}

/** The label of the first group the item would land in, or "Other". */
export function groupLabelFor(item: LibraryItem, rules: readonly GroupRule[]): string {
  return rules.find((rule) => ruleMatches(item, rule))?.label ?? 'Other';
}

/**
 * The row the policy editor previews, from the ticked rows in tick order (S12.6): backlog rows
 * first, then the rest; within each, the most recently ticked. None ticked → no preview.
 */
export function previewItem(
  groups: readonly { readonly items: readonly LibraryItem[] }[],
  tickOrder: readonly string[],
): LibraryItem | null {
  const byId = new Map(groups.flatMap((group) => group.items.map((item) => [item.entry_id, item])));
  const ticked = [...tickOrder]
    .reverse()
    .map((id) => byId.get(id))
    .filter((item): item is LibraryItem => item !== undefined);
  return ticked.find((item) => item.status === 'backlog') ?? ticked[0] ?? null;
}
