import { useEffect, useMemo, useRef } from 'react';
import { useLocation } from 'react-router';

import type { SideStats } from '../../shared/api/client.ts';
import { DataTable, EChart, useChartTokens } from '../../shared/charts/index.ts';
import { chartSubjects, explorerOption, fmt, perspectiveName } from './panelCharts.ts';
import { useSideExplorer } from './sideApi.ts';

/** Chart 14, the single-subject explorer: ratings in PLAY ORDER with the moving average. */
export function ExplorerSection({
  datasetId,
  stats,
  subjectId,
  perspective,
  onChange,
}: {
  datasetId: string;
  stats: SideStats;
  subjectId: string | null;
  perspective: string;
  onChange: (subjectId: string, perspective: string) => void;
}) {
  const tokens = useChartTokens();
  const subjects = chartSubjects(stats);
  const subject = subjects.find((s) => s.id === subjectId) ?? subjects[0] ?? null;
  const query = useSideExplorer(datasetId, subject?.id ?? null, perspective);
  const option = useMemo(
    () => (query.data ? explorerOption(query.data, stats, tokens) : null),
    [query.data, stats, tokens],
  );
  const title = '14. Explorer';
  const section = useRef<HTMLElement>(null);
  const { hash } = useLocation();
  const scrolled = useRef(false);
  const ready = query.data !== undefined;
  // `#explorer` (the entry card's link) scrolls here once the explorer has drawn, when the
  // charts above it have their final height (S21.2, round 2).
  useEffect(() => {
    if (ready && hash === '#explorer' && !scrolled.current) {
      scrolled.current = true;
      section.current?.scrollIntoView?.();
    }
  }, [ready, hash]);
  return (
    <section ref={section} className="side-section" id="explorer" aria-label={title}>
      <div className="side-section-head">
        <h2>{title}</h2>
        <div className="side-filters">
          <label>
            Subject{' '}
            <select
              value={subject?.id ?? ''}
              onChange={(event) => {
                onChange(event.target.value, perspective);
              }}
            >
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Perspective{' '}
            <select
              value={perspective}
              onChange={(event) => {
                if (subject) {
                  onChange(subject.id, event.target.value);
                }
              }}
            >
              {stats.perspectives.map((p) => (
                <option key={p.perspective.key} value={p.perspective.key}>
                  {perspectiveName(p.perspective)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
      {subject === null && <p className="muted">No subject has items yet.</p>}
      {query.isError && (
        <p role="alert" className="error">
          Couldn't load the explorer: {query.error.message}
        </p>
      )}
      {query.data && option && (
        <div className="side-card side-card-wide">
          <p className="muted side-footnote">
            {query.data.points.length} rated in play order · moving average over ±
            {stats.parameters.moving_average_half_window} items
          </p>
          {query.data.points.length === 0 ? (
            <p className="muted">Nothing rated in this perspective.</p>
          ) : (
            <>
              <EChart
                option={option}
                tokens={tokens}
                label={`Ratings of ${subject?.label ?? ''} in play order with the moving average`}
              />
              <DataTable
                caption="Ratings in play order"
                head={['#', 'Item', 'Category', 'Rating', 'Moving average']}
                rows={query.data.points.map((p) => [
                  p.number,
                  p.name,
                  p.category,
                  p.rating,
                  fmt(p.moving_average),
                ])}
              />
            </>
          )}
        </div>
      )}
    </section>
  );
}
