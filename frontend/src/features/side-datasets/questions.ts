// The question table in English, built from the structured answers (README §10, stage 20 notes).
import type { SideCountSummary, SideRanking, SideStats } from '../../shared/api/client.ts';
import { NONE } from '../library/index.ts';
import { fmt, perspectiveName, subjectNames } from './panelCharts.ts';

type PerspectiveQuestions = SideStats['questions']['perspectives'][number];
type RankingKey = Exclude<keyof PerspectiveQuestions, 'perspective' | 'excluded'>;

export const RANKING_QUESTIONS: readonly { key: RankingKey; label: string }[] = [
  { key: 'highest_mean', label: 'Highest mean' },
  { key: 'lowest_mean', label: 'Lowest mean' },
  { key: 'most_consistent', label: 'Most consistent (lowest SD)' },
  { key: 'most_variable', label: 'Most variable (highest SD)' },
  { key: 'biggest_increase', label: 'Biggest rise (trend slope)' },
  { key: 'biggest_increase_without_dlc', label: 'Biggest rise without DLC' },
];

function names(ids: readonly string[], lookup: ReadonlyMap<string, string>): string {
  return ids.map((id) => lookup.get(id) ?? '?').join(' / ');
}

/** "Bloodborne (4.55); within the margin: Dark Souls 1, Elden Ring". */
export function rankingText(
  ranking: SideRanking | null,
  lookup: ReadonlyMap<string, string>,
): string {
  if (ranking === null) {
    return NONE;
  }
  const head = `${names(ranking.subject_ids, lookup)} (${fmt(ranking.value)})`;
  if (ranking.within_margin.length === 0) {
    return head;
  }
  return `${head}; within the margin: ${ranking.within_margin
    .map((id) => lookup.get(id) ?? '?')
    .join(', ')}`;
}

export function countText(count: SideCountSummary): string {
  if (count.compared === 0) {
    return 'nothing to compare';
  }
  return `${String(count.higher)} of ${String(count.compared)} (clearly: ${String(count.clearly_higher)})`;
}

export interface QuestionTable {
  readonly head: readonly string[];
  readonly rows: readonly (readonly string[])[];
  readonly counts: readonly (readonly [string, string])[];
}

export function questionTable(stats: SideStats): QuestionTable {
  const lookup = subjectNames(stats);
  const perspectives = stats.questions.perspectives;
  const rows = RANKING_QUESTIONS.map(({ key, label }) => [
    label,
    ...perspectives.map((p) => rankingText(p[key], lookup)),
  ]);
  rows.push([
    'Left out (small sample)',
    ...perspectives.map((p) => (p.excluded.length > 0 ? names(p.excluded, lookup) : NONE)),
  ]);
  const [first = 'First group', second = 'second group'] = stats.groups;
  const [base = 'base game', dlc = 'DLC'] = stats.sources;
  const q = stats.questions;
  return {
    head: ['', ...perspectives.map((p) => perspectiveName(p.perspective))],
    rows,
    counts: [
      [`${first} rated higher than ${second}`, countText(q.first_group_higher)],
      [`${dlc} rated higher than ${base}`, countText(q.dlc_higher)],
      ['Ratings rise over the game', countText(q.rising)],
      ['Ratings rise over the game without DLC', countText(q.rising_without_dlc)],
    ],
  };
}
