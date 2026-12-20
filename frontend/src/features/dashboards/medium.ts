// The dashboards' MEDIUM (README §6): one choice for the preset dashboard and YEAR IN REVIEW,
// remembered in the browser.
import type { Medium } from '../../shared/api/client.ts';
import { useStoredState } from '../../shared/ui/useStoredState.ts';
import { ENABLED_MEDIA } from '../library/index.ts';

export const DASHBOARD_MEDIUM_KEY = 'mediary.dashboards.medium';

export function useDashboardMedium(): [Medium, (medium: Medium) => void] {
  return useStoredState<Medium>(DASHBOARD_MEDIUM_KEY, 'game', ENABLED_MEDIA);
}
