// TanStack Query hooks for the named DASHBOARDS (stage 39).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiRequest, type SavedDashboard, type WidgetConfig } from '../../shared/api/client.ts';
import { DASHBOARDS_KEY } from '../../shared/api/queryKeys.ts';

export const SAVED_KEY = [DASHBOARDS_KEY, 'saved'] as const;

export function useSavedDashboards() {
  return useQuery({
    queryKey: [...SAVED_KEY],
    queryFn: ({ signal }) => apiRequest('get', '/api/dashboards/saved', { signal }),
  });
}

export interface DashboardBody {
  readonly name: string;
  readonly widgets: readonly WidgetConfig[];
}

export function useSaveDashboard() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string | null; body: DashboardBody }) => {
      const payload = { name: body.name, widgets: [...body.widgets] };
      return id === null
        ? apiRequest('post', '/api/dashboards/saved', { body: payload })
        : apiRequest('put', '/api/dashboards/saved/{dashboard_id}', {
            params: { dashboard_id: id },
            body: payload,
          });
    },
    onSuccess: (made) => {
      // Show the new or renamed dashboard at once, then refetch the list.
      client.setQueryData<SavedDashboard[]>([...SAVED_KEY], (old) =>
        old === undefined ? [made] : [...old.filter((d) => d.id !== made.id), made],
      );
      return client.invalidateQueries({ queryKey: [...SAVED_KEY] });
    },
  });
}

export function useDeleteDashboard() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiRequest('delete', '/api/dashboards/saved/{dashboard_id}', {
        params: { dashboard_id: id },
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: [...SAVED_KEY] }),
  });
}
