import { useState } from 'react';
import { Link } from 'react-router';

import type { Medium, PeriodMode } from '../../shared/api/client.ts';
import { useStoredState } from '../../shared/ui/useStoredState.ts';
import { MediumSelect } from '../library/index.ts';
import { usePeriods, useWidget, type DashboardScope } from './dashboardsApi.ts';
import { useDashboardMedium } from './medium.ts';
import { ALL_LABELS, modeLabel, playedChoices, releaseChoices } from './scope.ts';
import {
  CountsWidget,
  DistributionsWidget,
  HallOfFameWidget,
  ScatterWidget,
  TopByYearWidget,
} from './Widgets.tsx';
import './dashboards.css';

const MODES: readonly PeriodMode[] = ['played', 'release'];

/** Period selector choices: PERIODS for played, years with entries for release. */
function usePeriodChoices(medium: Medium, mode: PeriodMode) {
  const periods = usePeriods();
  const years = useWidget('counts', { medium, mode: 'release', period: null }, mode === 'release');
  if (mode === 'played') {
    return playedChoices(periods.data ?? []);
  }
  return releaseChoices(years.data?.rows ?? []);
}

/** The preset dashboard (README §6): counts, distributions, scatter, HoF tables, top per year. */
export function DashboardPage() {
  const [mode, setMode] = useStoredState<PeriodMode>('mediary.dashboards.mode', 'played', MODES);
  const [medium, setMedium] = useDashboardMedium();
  const [period, setPeriod] = useState<string | null>(null);
  const choices = usePeriodChoices(medium, mode);
  const scope: DashboardScope = { medium, mode, period };
  const reviewTarget = mode === 'played' ? (period ?? choices[0]?.value ?? null) : null;

  return (
    <section className="page dashboards-page">
      <header className="dash-header">
        <h1>Dashboards</h1>
        <div className="dash-filters">
          <MediumSelect
            value={medium}
            onChange={(next) => {
              setMedium(next);
              setPeriod(null);
            }}
          />
          <div role="radiogroup" aria-label="Count by" className="dash-toggle">
            {MODES.map((m) => (
              <button
                key={m}
                type="button"
                role="radio"
                aria-checked={mode === m}
                className={mode === m ? 'active' : undefined}
                onClick={() => {
                  setMode(m);
                  setPeriod(null);
                }}
              >
                {modeLabel(m, medium)}
              </button>
            ))}
          </div>
          <label>
            <select
              aria-label={mode === 'played' ? 'Period' : 'Release year'}
              value={period ?? ''}
              onChange={(event) => {
                setPeriod(event.target.value || null);
              }}
            >
              <option value="">{ALL_LABELS[mode]}</option>
              {choices.map((choice) => (
                <option key={choice.value} value={choice.value}>
                  {choice.label}
                </option>
              ))}
            </select>
          </label>
          {reviewTarget && (
            <Link to={`/dashboards/year-in-review/${reviewTarget}`} className="dash-review-link">
              Year in review →
            </Link>
          )}
        </div>
      </header>
      <div className="dash-grid">
        <CountsWidget scope={scope} />
        <DistributionsWidget scope={scope} />
        <ScatterWidget scope={scope} />
        <HallOfFameWidget scope={scope} />
        <TopByYearWidget scope={scope} />
      </div>
    </section>
  );
}
