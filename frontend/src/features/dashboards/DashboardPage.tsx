import { useState } from 'react';
import { Link, useSearchParams } from 'react-router';

import type { Medium, PeriodMode } from '../../shared/api/client.ts';
import { useStoredState } from '../../shared/ui/useStoredState.ts';
import { useIsPhone } from '../../shared/ui/useMediaQuery.ts';
import { usePlatforms } from '../entry/entryApi.ts';
import { MediumSelect, mediumLabel } from '../library/index.ts';
import type { DashboardScope } from './dashboardsApi.ts';
import { useDashboardMedium } from './medium.ts';
import { PeriodControls } from './PeriodControls.tsx';
import { MODES, usePeriodChoices } from './periodChoices.ts';
import { SavedDashboardView } from './SavedDashboard.tsx';
import { PRESET, presetWidgets, uniqueName } from './savedDashboards.ts';
import { useSaveDashboard, useSavedDashboards } from './savedDashboardsApi.ts';
import {
  CountsWidget,
  DistributionsWidget,
  HallOfFameWidget,
  ScatterWidget,
  TopByYearWidget,
} from './Widgets.tsx';
import './dashboards.css';

const EMPTY: never[] = [];

/** The preset page (README §6): counts, distributions, scatter, HoF tables, top per year. */
function PresetDashboard({
  medium,
  setMedium,
  onCopy,
  copying,
}: {
  medium: Medium;
  setMedium: (medium: Medium) => void;
  onCopy: (() => void) | null;
  copying: boolean;
}) {
  const [mode, setMode] = useStoredState<PeriodMode>('mediary.dashboards.mode', 'played', MODES);
  const [period, setPeriod] = useState<string | null>(null);
  const choices = usePeriodChoices([medium], mode);
  const scope: DashboardScope = { medium, mode, period };
  const reviewTarget = mode === 'played' ? (period ?? choices[0]?.value ?? null) : null;

  return (
    <>
      <div className="dash-filters">
        <MediumSelect
          value={medium}
          onChange={(next) => {
            setMedium(next);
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
        {reviewTarget && (
          <Link to={`/dashboards/year-in-review/${reviewTarget}`} className="dash-review-link">
            Year in review →
          </Link>
        )}
        {onCopy && (
          <button type="button" onClick={onCopy} disabled={copying}>
            Copy to a new dashboard
          </button>
        )}
      </div>
      <div className="dash-grid">
        <CountsWidget scope={scope} />
        <DistributionsWidget scope={scope} />
        <ScatterWidget scope={scope} />
        <HallOfFameWidget scope={scope} />
        <TopByYearWidget scope={scope} />
      </div>
    </>
  );
}

/** Dashboards: the preset page and the named dashboards (stage 39), picked at the top. The
 * choice is in the URL (`?d=<id>`), so a reload or the sidebar's section memory keeps it. */
export function DashboardPage() {
  const [medium, setMedium] = useDashboardMedium();
  const [params, setParams] = useSearchParams();
  const isPhone = useIsPhone();
  const saved = useSavedDashboards();
  const platforms = usePlatforms().data ?? EMPTY;
  const save = useSaveDashboard();
  const dashboards = saved.data ?? EMPTY;
  const wanted = params.get('d') ?? PRESET;
  const current = dashboards.find((d) => d.id === wanted) ?? null;
  const select = (id: string) => {
    setParams(id === PRESET ? {} : { d: id });
  };

  const copyPreset = () => {
    const name = uniqueName(
      `${mediumLabel(medium)} preset`,
      dashboards.map((d) => d.name),
    );
    save.mutate(
      { id: null, body: { name, widgets: presetWidgets(medium) } },
      {
        onSuccess: (made) => {
          select(made.id);
        },
      },
    );
  };

  return (
    <section className="page dashboards-page">
      <header className="dash-header">
        <h1>Dashboards</h1>
        <label>
          <select
            aria-label="Dashboard"
            value={current?.id ?? PRESET}
            onChange={(event) => {
              select(event.target.value);
            }}
          >
            <option value={PRESET}>Preset</option>
            {dashboards.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
      </header>
      {save.isError && (
        <p role="alert" className="error">
          {save.error.message}
        </p>
      )}
      {current === null && wanted !== PRESET && saved.isPending ? (
        <p className="muted">Loading…</p>
      ) : current === null ? (
        <PresetDashboard
          medium={medium}
          setMedium={setMedium}
          onCopy={isPhone ? null : copyPreset}
          copying={save.isPending}
        />
      ) : (
        <SavedDashboardView
          key={current.id}
          dashboard={current}
          all={dashboards}
          platforms={platforms}
          medium={medium}
          onSelect={select}
        />
      )}
    </section>
  );
}
