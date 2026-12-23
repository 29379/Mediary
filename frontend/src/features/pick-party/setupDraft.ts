// The setup as pure data: ticked ENTRIES and new works with their required choice.
import type { DatePrecision, SearchHit } from '../../shared/api/client.ts';
import type { PartySetupIn } from './pickPartyApi.ts';

export type Choice = 'one_time' | 'add_to_backlog';

export interface NewWorkDraft {
  readonly key: string; // the hit's leading source:id
  readonly title: string;
  readonly polish_title: string | null;
  readonly release_date: string | null;
  readonly release_precision: DatePrecision;
  readonly external_ids: Readonly<Record<string, string>>;
  readonly cover_url: string | null;
  readonly choice: Choice | null; // must be chosen before Start
  readonly priority: number | null; // required for add_to_backlog
}

export interface SetupDraft {
  readonly entryIds: readonly string[];
  readonly newWorks: readonly NewWorkDraft[];
}

export const EMPTY_SETUP: SetupDraft = { entryIds: [], newWorks: [] };

/** One key per work across setups (its external IDs, as the server matches new works). */
export function workKey(externalIds: Readonly<Record<string, string>>, title: string): string {
  const ids = Object.entries(externalIds)
    .map(([source, id]) => `${source}:${id}`)
    .sort();
  return ids.length > 0 ? ids.join('|') : `title:${title.toLowerCase()}`;
}

export function draftFromHit(hit: SearchHit): NewWorkDraft {
  return {
    key: workKey(hit.external_ids, hit.title),
    title: hit.title,
    polish_title: hit.polish_title,
    release_date: hit.release_date,
    release_precision: hit.release_precision,
    external_ids: hit.external_ids,
    cover_url: hit.cover_url,
    choice: null,
    priority: null,
  };
}

export function toggleEntry(draft: SetupDraft, entryId: string): SetupDraft {
  const ticked = draft.entryIds.includes(entryId);
  return {
    ...draft,
    entryIds: ticked ? draft.entryIds.filter((id) => id !== entryId) : [...draft.entryIds, entryId],
  };
}

export function addNewWork(draft: SetupDraft, work: NewWorkDraft): SetupDraft {
  if (draft.newWorks.some((w) => w.key === work.key)) return draft;
  return { ...draft, newWorks: [...draft.newWorks, work] };
}

export function updateNewWork(
  draft: SetupDraft,
  key: string,
  change: Partial<Pick<NewWorkDraft, 'choice' | 'priority'>>,
): SetupDraft {
  return {
    ...draft,
    newWorks: draft.newWorks.map((w) => (w.key === key ? { ...w, ...change } : w)),
  };
}

export function removeNewWork(draft: SetupDraft, key: string): SetupDraft {
  return { ...draft, newWorks: draft.newWorks.filter((w) => w.key !== key) };
}

/** Why Start can't run yet, or null. */
export function setupProblem(draft: SetupDraft): string | null {
  if (draft.entryIds.length + draft.newWorks.length === 0) {
    return 'Tick at least one entry or add a work.';
  }
  const undecided = draft.newWorks.find((w) => w.choice === null);
  if (undecided) return `Choose what happens to “${undecided.title}” afterwards.`;
  const noPriority = draft.newWorks.find((w) => w.choice === 'add_to_backlog' && !w.priority);
  if (noPriority) return `Give “${noPriority.title}” a PRIORITY (1–10).`;
  return null;
}

/** The API body (a complete draft only: see `setupProblem`). */
export function toSetupIn(draft: SetupDraft): PartySetupIn {
  return {
    entry_ids: [...draft.entryIds],
    new_works: draft.newWorks.map((w) => ({
      title: w.title,
      polish_title: w.polish_title,
      release_date: w.release_date,
      release_precision: w.release_precision,
      external_ids: { ...w.external_ids },
      choice: w.choice ?? 'one_time',
      priority: w.choice === 'add_to_backlog' ? w.priority : null,
    })),
  };
}

/** The setup of a running party (for "New set" with the ticks kept). */
export function draftFromParty(party: {
  entry_ids: readonly string[];
  new_works: readonly {
    title: string;
    polish_title: string | null;
    release_date: string | null;
    release_precision: DatePrecision;
    external_ids: Record<string, string>;
    choice: Choice;
    priority: number | null;
  }[];
}): SetupDraft {
  return {
    entryIds: [...party.entry_ids],
    newWorks: party.new_works.map((w) => ({
      key: workKey(w.external_ids, w.title),
      title: w.title,
      polish_title: w.polish_title,
      release_date: w.release_date,
      release_precision: w.release_precision,
      external_ids: w.external_ids,
      cover_url: null,
      choice: w.choice,
      priority: w.priority,
    })),
  };
}
