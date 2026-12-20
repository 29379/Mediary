// TanStack Query hooks for the preset dashboard and YEAR IN REVIEW.
import { useQuery } from '@tanstack/react-query';

import {
  apiRequest,
  type CountsOut,
  type DistributionsOut,
  type HallOfFameOut,
  type Medium,
  type PeriodMode,
  type ScatterOut,
  type TopByYearOut,
  type WidgetKind,
} from '../../shared/api/client.ts';
import { DASHBOARDS_KEY } from '../../shared/api/queryKeys.ts';

/** What every preset widget is filtered by: played vs release, and one PERIOD / year or all. */
export interface DashboardScope {
  readonly medium: Medium;
  readonly mode: PeriodMode;
  /** A PERIOD id (played) or a release year (release); null = all. */
  readonly period: string | null;
}

export interface WidgetData {
  readonly counts: CountsOut;
  readonly distributions: DistributionsOut;
  readonly scatter: ScatterOut;
  readonly 'hall-of-fame': HallOfFameOut;
  readonly 'top-by-year': TopByYearOut;
}

export { DASHBOARDS_KEY };

export function widgetKey(kind: WidgetKind, scope: DashboardScope): readonly unknown[] {
  return [DASHBOARDS_KEY, 'widget', kind, scope.medium, scope.mode, scope.period];
}

export function useWidget<K extends WidgetKind>(kind: K, scope: DashboardScope, enabled = true) {
  return useQuery({
    queryKey: widgetKey(kind, scope),
    queryFn: async ({ signal }) => {
      const data = await apiRequest('get', '/api/dashboards/widgets/{kind}', {
        params: { kind },
        query: { medium: scope.medium, period_mode: scope.mode, period: scope.period },
        signal,
      });
      return data as WidgetData[K];
    },
    enabled,
  });
}

export function yearInReviewKey(medium: Medium, period: string): readonly unknown[] {
  return [DASHBOARDS_KEY, 'year-in-review', medium, period];
}

export function useYearInReview(medium: Medium, period: string | null) {
  return useQuery({
    queryKey: yearInReviewKey(medium, period ?? ''),
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/dashboards/year-in-review/{period}', {
        params: { period: period ?? '' },
        query: { medium },
        signal,
      }),
    enabled: period !== null,
  });
}

export function usePeriods() {
  return useQuery({
    queryKey: ['periods'],
    queryFn: ({ signal }) => apiRequest('get', '/api/periods', { signal }),
    staleTime: Infinity,
  });
}
