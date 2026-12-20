import type { ReactNode } from 'react';
import { Link, Navigate, useNavigate, useParams } from 'react-router';

import type { DashItem, Medium, Status, YearInReviewOut } from '../../shared/api/client.ts';
import { MediumSelect, STATUS_LABELS, formatNumber } from '../library/index.ts';
import { STATUS_ORDER } from './chartOptions.ts';
import { usePeriods, useYearInReview } from './dashboardsApi.ts';
import { ItemTiles } from './ItemTiles.tsx';
import { useDashboardMedium } from './medium.ts';
import { playedChoices } from './scope.ts';
import './dashboards.css';

function gapNote(item: DashItem): string | undefined {
  if (item.quality === null || item.enjoyment === null) {
    return undefined;
  }
  const gap = item.enjoyment - item.quality;
  return `${gap > 0 ? '+' : ''}${formatNumber(gap)}★ enjoyment`;
}

function StatTiles({ data }: { data: YearInReviewOut }) {
  const statuses = STATUS_ORDER.filter((s: Status) => (data.counts[s] ?? 0) > 0);
  return (
    <dl className="yir-stats">
      {statuses.map((status) => (
        <div key={status} className="yir-stat">
          <dt>{STATUS_LABELS[status]}</dt>
          <dd>{data.counts[status]}</dd>
        </div>
      ))}
      <div className="yir-stat">
        <dt>Hours</dt>
        <dd>{formatNumber(data.hours.total)}</dd>
        <span className="muted">
          {data.hours.sessions} sessions
          {data.hours.unknown > 0 && ` · ${String(data.hours.unknown)} without hours`}
        </span>
      </div>
    </dl>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="dash-card dash-card-wide" aria-label={title}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function Review({ data, medium }: { data: YearInReviewOut; medium: Medium }) {
  return (
    <>
      <StatTiles data={data} />
      <div className="dash-grid">
        <Section title="❤️ Favourites">
          <ItemTiles items={data.favourites} medium={medium} empty="No favourites picked." />
        </Section>
        <Section title={`Finished (${String(data.finished.length)})`}>
          <ItemTiles items={data.finished} medium={medium} empty="Nothing finished." />
        </Section>
        <Section title="Best rated">
          <ItemTiles items={data.best} medium={medium} ranked empty="Nothing rated." />
        </Section>
        <Section title="Worst rated">
          <ItemTiles items={data.worst} medium={medium} ranked empty="Nothing rated." />
        </Section>
        <Section title="Biggest quality vs enjoyment gaps">
          <ItemTiles
            items={data.gaps}
            medium={medium}
            empty="No split ratings with a gap (unsplit imported scores are left out)."
            note={gapNote}
          />
        </Section>
      </div>
    </>
  );
}

/** YEAR IN REVIEW (README §6) for one PERIOD: `/dashboards/year-in-review/:period`. */
export function YearInReviewPage() {
  const { period } = useParams();
  const navigate = useNavigate();
  const periods = usePeriods();
  const choices = playedChoices(periods.data ?? []);
  const [medium, setMedium] = useDashboardMedium();
  const review = useYearInReview(medium, period ?? null);

  if (!period) {
    const newest = choices[0];
    if (newest) {
      return <Navigate to={`/dashboards/year-in-review/${newest.value}`} replace />;
    }
    return (
      <section className="page">
        <h1>Year in review</h1>
        <p className="muted">{periods.isPending ? 'Loading…' : 'No periods yet.'}</p>
      </section>
    );
  }

  const selected =
    choices.find((c) => c.value === period || c.label === period)?.value ?? review.data?.period.id;

  return (
    <section className="page dashboards-page">
      <header className="dash-header">
        <h1>Year in review{review.data ? `: ${review.data.period.name}` : ''}</h1>
        <div className="dash-filters">
          <MediumSelect value={medium} onChange={setMedium} />
          <select
            aria-label="Period"
            value={selected ?? ''}
            onChange={(event) => {
              void navigate(`/dashboards/year-in-review/${event.target.value}`);
            }}
          >
            {selected === undefined && <option value="">…</option>}
            {choices.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </select>
          <Link to="/dashboards" className="dash-review-link">
            ← Dashboards
          </Link>
        </div>
      </header>
      {review.isPending && <p className="muted">Loading…</p>}
      {review.isError && (
        <p role="alert" className="error">
          Couldn't load the review: {review.error.message}
        </p>
      )}
      {review.data && <Review data={review.data} medium={medium} />}
    </section>
  );
}
