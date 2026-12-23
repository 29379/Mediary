// The dashboards' MEDIUM (README §6): one choice for the preset dashboard and YEAR IN REVIEW,
// the same remembered MEDIUM as the library and QUICK-ADD (`shared/ui/currentMedium.ts`).
import type { Medium } from '../../shared/api/client.ts';
import { CURRENT_MEDIUM_KEY, useCurrentMedium } from '../../shared/ui/currentMedium.ts';
import { ENABLED_MEDIA } from '../library/index.ts';

export const DASHBOARD_MEDIUM_KEY = CURRENT_MEDIUM_KEY;

export function useDashboardMedium(): [Medium, (medium: Medium) => void] {
  return useCurrentMedium(ENABLED_MEDIA);
}
