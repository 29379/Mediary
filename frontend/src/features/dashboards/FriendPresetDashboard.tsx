import { useState } from 'react';

import type { Medium, PeriodMode } from '../../shared/api/client.ts';
import { MediumSelect } from '../library/index.ts';
import type { DashboardScope } from './dashboardsApi.ts';
import { EntryLinksContext } from './entryLinks.ts';
import { PeriodControls } from './PeriodControls.tsx';
import { usePeriodChoices } from './periodChoices.ts';
import {
  CountsWidget,
  DistributionsWidget,
  HallOfFameWidget,
  ScatterWidget,
  TopByYearWidget,
} from './Widgets.tsx';
import './dashboards.css';

/** The preset dashboard page over a friend's data (stage 42): MEDIUM + period picker and the
 * 5 preset widgets, read-only (items don't open my entry pages). */
export function FriendPresetDashboard({
  friendId,
  medium,
  onMedium,
}: {
  friendId: string;
  medium: Medium;
  onMedium: (medium: Medium) => void;
}) {
  const [mode, setMode] = useState<PeriodMode>('played');
  const [period, setPeriod] = useState<string | null>(null);
  const choices = usePeriodChoices([medium], mode, friendId);
  const scope: DashboardScope = { medium, mode, period, friendId };
  return (
    <EntryLinksContext value={false}>
      <div className="dash-filters">
        <MediumSelect
          value={medium}
          onChange={(next) => {
            onMedium(next);
            setPeriod(null);
          }}
        />
        <PeriodControls
          medium={medium}
          mode={mode}
          period={period}
          choices={choices}
          onMode={(next) => {
            setMode(next);
            setPeriod(null);
          }}
          onPeriod={setPeriod}
        />
      </div>
      <div className="dash-grid">
        <CountsWidget scope={scope} />
        <DistributionsWidget scope={scope} />
        <ScatterWidget scope={scope} />
        <HallOfFameWidget scope={scope} />
        <TopByYearWidget scope={scope} />
      </div>
    </EntryLinksContext>
  );
}
