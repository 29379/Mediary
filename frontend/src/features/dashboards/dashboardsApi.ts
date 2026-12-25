// TanStack Query hooks for the preset dashboard and YEAR IN REVIEW.
import { keepPreviousData, useQuery } from '@tanstack/react-query';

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
  /** Stage 39: only SESSIONS on this PLATFORM (a saved widget's filter); absent = all. */
  readonly platformId?: string | null;
  /** Stage 42: the widget runs over this friend's data instead of mine. */
  readonly friendId?: string | null;
  /** Stage 45: top-by-year's quality share (its slider); absent = the server default. */
  readonly qualityShare?: number;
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
  const base = [DASHBOARDS_KEY, 'widget', kind, scope.medium, scope.mode, scope.period];
  const withPlatform = scope.platformId ? [...base, scope.platformId] : base;
  const withFriend = scope.friendId ? [...withPlatform, 'friend', scope.friendId] : withPlatform;
  return scope.qualityShare === undefined
    ? withFriend
    : [...withFriend, 'share', scope.qualityShare];
}

/** `keepPrevious`: show the last data while a changed key loads (top-by-year's slider). */
export function useWidget<K extends WidgetKind>(
  kind: K,
  scope: DashboardScope,
  enabled = true,
  keepPrevious = false,
) {
  return useQuery({
    queryKey: widgetKey(kind, scope),
    queryFn: async ({ signal }) => {
      const share = scope.qualityShare === undefined ? {} : { quality_share: scope.qualityShare };
      if (scope.friendId) {
        const friendData = await apiRequest('get', '/api/friends/{friend_id}/widgets/{kind}', {
          params: { friend_id: scope.friendId, kind },
          query: {
            medium: scope.medium,
            period_mode: scope.mode,
            period: scope.period,
            ...share,
          },
          signal,
        });
        return friendData as WidgetData[K];
      }
      const data = await apiRequest('get', '/api/dashboards/widgets/{kind}', {
        params: { kind },
        query: {
          medium: scope.medium,
          period_mode: scope.mode,
          period: scope.period,
          ...(scope.platformId ? { platform_id: scope.platformId } : {}),
          ...share,
        },
        signal,
      });
      return data as WidgetData[K];
    },
    enabled,
    ...(keepPrevious ? { placeholderData: keepPreviousData } : {}),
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

/** A friend's PERIODS (stage 42), for the period picker of their preset page. */
export function useFriendPeriods(friendId: string | null) {
  return useQuery({
    queryKey: [DASHBOARDS_KEY, 'friend-periods', friendId],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/friends/{friend_id}/periods', {
        params: { friend_id: friendId ?? '' },
        signal,
      }),
    enabled: friendId !== null,
  });
}
