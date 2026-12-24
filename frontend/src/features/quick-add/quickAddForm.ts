// QUICK-ADD form state (README §11): what to add (a search hit or a manual entry) and how.
import type { Medium, QuickAddIn, SearchHit } from '../../shared/api/client.ts';

export type QuickAddMode = 'backlog' | 'done';
export type DoneStatus = 'finished' | 'dropped';

export const DONE_STATUSES: readonly DoneStatus[] = ['finished', 'dropped'];

/** The WORK being added: a search hit, or one typed by hand ("not found"). */
export type QuickAddTarget = { readonly hit: SearchHit } | { readonly manual: true };

/**
 * Extra manual-entry fields of a MEDIUM (stage 36: books): its makers, sent under the MEDIUM's
 * `creator_detail` (backend `library/defaults/media.toml`), and its LENGTH in its own unit.
 */
export interface ManualExtras {
  readonly creatorLabel: string;
  readonly creatorDetail: string;
  readonly lengthLabel: string;
  // Why a hand-typed one may not be matched (K.28): exact title + year is needed to accept a hit.
  readonly matchHint: string;
}

export const MANUAL_EXTRAS: Partial<Record<Medium, ManualExtras>> = {
  book: {
    creatorLabel: 'Author',
    creatorDetail: 'authors',
    lengthLabel: 'Pages',
    matchHint:
      'Without a year the book always goes to Import review. Type the author as Open Library ' +
      'spells it (“J.R.R. Tolkien”, not “Tolkien”), or the match is not accepted.',
  },
  // A show's LENGTH is its whole runtime (episodes x episode runtime), in minutes.
  tv: {
    creatorLabel: 'Creator',
    creatorDetail: 'creators',
    lengthLabel: 'Total runtime (min)',
    matchHint: 'Without a year the show always goes to Import review.',
  },
};

export interface QuickAddState {
  readonly mode: QuickAddMode;
  readonly priority: number | null; // backlog only
  readonly status: DoneStatus; // done only
  readonly quality: number | null; // stars, 0.5–5
  readonly enjoyment: number | null;
  readonly note: string;
  // The manual entry's fields.
  readonly title: string;
  readonly polishTitle: string;
  readonly year: string;
  readonly creator: string; // MANUAL_EXTRAS only
  readonly length: string;
}

export const INITIAL_FORM: QuickAddState = {
  mode: 'backlog',
  priority: null,
  status: 'finished',
  quality: null,
  enjoyment: null,
  note: '',
  title: '',
  polishTitle: '',
  year: '',
  creator: '',
  length: '',
};

/** A form for a new target; a manual entry starts with the search text as its title. */
export function startForm(target: QuickAddTarget, query = ''): QuickAddState {
  return 'manual' in target ? { ...INITIAL_FORM, title: query.trim() } : INITIAL_FORM;
}

const YEAR = /^\d{4}$/;
const WHOLE = /^\d+$/;

/** What stops the form from being sent; empty when it is ready. */
export function formProblems(state: QuickAddState, target: QuickAddTarget): string[] {
  const problems: string[] = [];
  if ('manual' in target) {
    if (state.title.trim() === '') {
      problems.push('Enter a title.');
    }
    const year = state.year.trim();
    if (year !== '' && !YEAR.test(year)) {
      problems.push('The year has four digits.');
    }
    const length = state.length.trim();
    if (length !== '' && (!WHOLE.test(length) || Number(length) === 0)) {
      problems.push('The length is a whole number above 0.');
    }
  }
  return problems;
}

function work(medium: Medium, target: QuickAddTarget, state: QuickAddState) {
  if ('hit' in target) {
    const { hit } = target;
    return {
      title: hit.title,
      polish_title: hit.polish_title,
      release_date: hit.release_date,
      release_precision: hit.release_precision,
      external_ids: hit.external_ids,
      details: {},
    };
  }
  const year = state.year.trim();
  const extras = MANUAL_EXTRAS[medium];
  const creator = state.creator.trim();
  const length = state.length.trim();
  return {
    title: state.title.trim(),
    polish_title: state.polishTitle.trim() || null,
    release_date: year ? `${year}-01-01` : null,
    release_precision: year ? ('year' as const) : ('unknown' as const),
    external_ids: {},
    details: extras && creator ? { [extras.creatorDetail]: [creator] } : {},
    ...(extras && length ? { length: Number(length) } : {}),
  };
}

/** The `POST /api/quick-add` body. A done entry is finished or dropped today. */
export function quickAddBody(
  medium: Medium,
  target: QuickAddTarget,
  state: QuickAddState,
): QuickAddIn {
  const base = { medium, force: false, ...work(medium, target, state) };
  if (state.mode === 'backlog') {
    return { ...base, priority: state.priority };
  }
  return {
    ...base,
    done: {
      status: state.status,
      quality: state.quality,
      enjoyment: state.enjoyment,
      note: state.note.trim() || null,
    },
  };
}

/** "Hades (2018)": a hit's title with its year. */
export function hitLabel(hit: Pick<SearchHit, 'title' | 'year'>): string {
  return hit.year === null ? hit.title : `${hit.title} (${String(hit.year)})`;
}
