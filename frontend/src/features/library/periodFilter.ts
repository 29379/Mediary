// The library's PERIOD filter (ADR-0022): All periods (the default) or one PERIOD, one choice
// for every MEDIUM, remembered in the browser so it survives tabs, MEDIUM chips and reloads.
// The server keeps the Backlog and the entries with no PERIOD whatever is chosen.
import { useQuery } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useState } from 'react';

import { apiRequest, type PeriodOut } from '../../shared/api/client.ts';
import { PERIODS_KEY } from '../../shared/api/queryKeys.ts';

export const PERIOD_FILTER_KEY = 'mediary.library.period';

/** The remembered PERIOD id, or null for All periods. */
export function readPeriodChoice(): string | null {
  try {
    const stored = window.localStorage.getItem(PERIOD_FILTER_KEY);
    return stored === null || stored === '' ? null : stored;
  } catch {
    return null;
  }
}

export function storePeriodChoice(periodId: string | null): void {
  try {
    if (periodId === null) {
      window.localStorage.removeItem(PERIOD_FILTER_KEY);
    } else {
      window.localStorage.setItem(PERIOD_FILTER_KEY, periodId);
    }
  } catch {
    // Storage unavailable (private mode): the choice lasts for this visit only.
  }
}

function startOf(period: PeriodOut): string {
  return period.start_date ?? period.end_date ?? '';
}

/** The select's order: the newest PERIOD first, undated buckets (Childhood) last. */
export function newestFirst(periods: readonly PeriodOut[]): PeriodOut[] {
  return [...periods].sort((a, b) => startOf(b).localeCompare(startOf(a)));
}

/** The PERIOD to send: `undefined` while the list that proves a stored PERIOD still exists is
 * loading, null for All periods (also for a PERIOD that is gone, or when the list failed). */
export function effectivePeriod(
  stored: string | null,
  periods: readonly PeriodOut[] | undefined,
  failed: boolean,
): string | null | undefined {
  if (stored === null || failed) {
    return null;
  }
  if (periods === undefined) {
    return undefined;
  }
  return periods.some((period) => period.id === stored) ? stored : null;
}

export interface PeriodFilter {
  /** The PERIODS for the select, newest first. */
  readonly periods: readonly PeriodOut[];
  /** The chosen PERIOD id, null = All periods, undefined = not known yet. */
  readonly period: string | null | undefined;
  readonly choose: (periodId: string | null) => void;
}

export function usePeriodFilter(): PeriodFilter {
  const query = useQuery({
    queryKey: PERIODS_KEY,
    queryFn: ({ signal }) => apiRequest('get', '/api/periods', { signal }),
  });
  const [stored, setStored] = useState(readPeriodChoice);
  const period = effectivePeriod(stored, query.data, query.isError);

  useEffect(() => {
    // A remembered PERIOD that no longer exists (a pruned year) is forgotten.
    if (stored !== null && period === null && query.data !== undefined) {
      storePeriodChoice(null); // the state keeps it, but `period` already reads null
    }
  }, [stored, period, query.data]);

  const choose = useCallback((periodId: string | null) => {
    storePeriodChoice(periodId);
    setStored(periodId);
  }, []);
  const periods = useMemo(() => newestFirst(query.data ?? []), [query.data]);
  return { periods, period, choose };
}
