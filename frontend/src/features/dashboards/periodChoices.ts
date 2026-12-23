// Period choices for the dashboards' period picker (preset page and named dashboards).
import { useQueries } from '@tanstack/react-query';

import {
  apiRequest,
  type CountsOut,
  type Medium,
  type PeriodMode,
} from '../../shared/api/client.ts';
import { useFriendPeriods, usePeriods, widgetKey } from './dashboardsApi.ts';
import { playedChoices, releaseChoices, type PeriodChoice } from './scope.ts';

export const MODES: readonly PeriodMode[] = ['played', 'release'];

/** Period selector choices: PERIODS for played; for release, the years with entries in any of
 * the given MEDIUMS (one MEDIUM on the preset page, every widget's on a saved dashboard). */
export function usePeriodChoices(
  media: readonly Medium[],
  mode: PeriodMode,
  friendId: string | null = null,
): PeriodChoice[] {
  const mine = usePeriods();
  const theirs = useFriendPeriods(friendId);
  const periods = friendId === null ? mine : theirs;
  const years = useQueries({
    queries: media.map((medium) => {
      const scope = { medium, mode: 'release' as const, period: null, friendId };
      return {
        queryKey: widgetKey('counts', scope),
        queryFn: async ({ signal }: { signal: AbortSignal }) =>
          (friendId === null
            ? await apiRequest('get', '/api/dashboards/widgets/{kind}', {
                params: { kind: 'counts' },
                query: { medium, period_mode: 'release' },
                signal,
              })
            : await apiRequest('get', '/api/friends/{friend_id}/widgets/{kind}', {
                params: { friend_id: friendId, kind: 'counts' },
                query: { medium, period_mode: 'release' },
                signal,
              })) as CountsOut,
        enabled: mode === 'release',
      };
    }),
  });
  if (mode === 'played') {
    return playedChoices(periods.data ?? []);
  }
  const merged = new Map<string, PeriodChoice>();
  for (const result of years) {
    for (const choice of releaseChoices(result.data?.rows ?? [])) {
      merged.set(choice.value, choice);
    }
  }
  return [...merged.values()].sort((a, b) => Number(b.value) - Number(a.value));
}
