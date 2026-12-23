// Pure helpers for the dashboard's period selector.
import type { CountRow, Medium, PeriodMode, PeriodOut } from '../../shared/api/client.ts';
import { PLAYED_VERB } from '../library/index.ts';

export interface PeriodChoice {
  readonly value: string;
  readonly label: string;
}

/** The period selector's mode label; "played" follows the medium (round 4: "Period watched"). */
export function modeLabel(mode: PeriodMode, medium: Medium): string {
  return mode === 'played' ? `Period ${PLAYED_VERB[medium]}` : 'Release year';
}

export const ALL_LABELS: Record<PeriodMode, string> = {
  played: 'All periods',
  release: 'All years',
};

/** Played: every PERIOD, newest first (yearly periods sort by name; undated ones go last). */
export function playedChoices(
  periods: readonly Pick<PeriodOut, 'id' | 'name' | 'start_date'>[],
): PeriodChoice[] {
  const sortKey = (p: Pick<PeriodOut, 'start_date'>) => p.start_date ?? '';
  return [...periods]
    .sort((a, b) => sortKey(b).localeCompare(sortKey(a)) || a.name.localeCompare(b.name))
    .map((p) => ({ value: p.id, label: p.name }));
}

/** Release: the years that have entries (rows of the all-years counts), newest first. */
export function releaseChoices(rows: readonly CountRow[]): PeriodChoice[] {
  return rows
    .filter((row) => /^\d+$/.test(row.key))
    .map((row) => ({ value: row.key, label: row.label }))
    .reverse();
}
