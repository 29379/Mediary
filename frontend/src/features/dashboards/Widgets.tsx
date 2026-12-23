import type { UseQueryResult } from '@tanstack/react-query';
import { useMemo, type ReactNode } from 'react';
import { useNavigate } from 'react-router';

import type { CountRow, DistributionsOut } from '../../shared/api/client.ts';
import { DataTable, EChart, useChartTokens } from '../../shared/charts/index.ts';
import { PLAYED_VERB, STATUS_LABELS, formatNumber } from '../library/index.ts';
import {
  countsOption,
  distributionsOption,
  itemLabel,
  presentStatuses,
  scatterOption,
} from './chartOptions.ts';
import { useWidget, type DashboardScope } from './dashboardsApi.ts';
import { useEntryLinks } from './entryLinks.ts';
import { ItemTiles } from './ItemTiles.tsx';

/** A titled card that shows the query's loading / error state, then its content. */
export function WidgetCard<T>({
  title,
  query,
  wide = false,
  children,
}: {
  title: string;
  query: UseQueryResult<T>;
  wide?: boolean;
  children: (data: T) => ReactNode;
}) {
  return (
    <section className={wide ? 'dash-card dash-card-wide' : 'dash-card'} aria-label={title}>
      <h2>{title}</h2>
      {query.isPending && <p className="muted">Loading…</p>}
      {query.isError && (
        <p role="alert" className="error">
          Couldn't load this widget: {query.error.message}
        </p>
      )}
      {query.data !== undefined && children(query.data)}
    </section>
  );
}

function CountsChart({ rows }: { rows: readonly CountRow[] }) {
  const tokens = useChartTokens();
  const option = useMemo(() => countsOption(rows, tokens), [rows, tokens]);
  const statuses = presentStatuses(rows);
  if (rows.length === 0) {
    return <p className="muted">Nothing in this scope yet.</p>;
  }
  return (
    <>
      <EChart option={option} tokens={tokens} label="Counts per period and status" />
      <DataTable
        caption="Counts per period and status"
        head={['', ...statuses.map((s) => STATUS_LABELS[s]), 'Total']}
        rows={rows.map((row) => [row.label, ...statuses.map((s) => row.counts[s] ?? 0), row.total])}
      />
    </>
  );
}

/** Saved widgets (stage 39) override the preset title and width. */
export interface WidgetProps {
  readonly scope: DashboardScope;
  readonly title?: string | null;
  readonly wide?: boolean;
}

export function CountsWidget({ scope, title, wide = true }: WidgetProps) {
  const query = useWidget('counts', scope);
  const fallback = scope.mode === 'played' ? 'Sessions per period' : 'Entries per release year';
  return (
    <WidgetCard title={title ?? fallback} query={query} wide={wide}>
      {(data) => (
        <>
          {data.backlog !== null && data.backlog !== undefined && (
            <p className="dash-note muted">
              Backlog: {formatNumber(data.backlog)} not {PLAYED_VERB[scope.medium]} yet (no period,
              so not in the chart)
            </p>
          )}
          <CountsChart rows={data.rows} />
        </>
      )}
    </WidgetCard>
  );
}

function DistributionsChart({ data }: { data: DistributionsOut }) {
  const tokens = useChartTokens();
  const option = useMemo(() => distributionsOption(data, tokens), [data, tokens]);
  return (
    <>
      <p className="dash-note muted">
        {data.rated} rated
        {data.unsplit > 0 && ` · ${String(data.unsplit)} unsplit (one imported score in both)`}
      </p>
      <EChart option={option} tokens={tokens} label="Quality and enjoyment rating distributions" />
      <DataTable
        caption="Ratings per half star"
        head={['Stars', 'Quality', 'Enjoyment']}
        rows={data.buckets.map((b) => [`${formatNumber(b.stars)}★`, b.quality, b.enjoyment])}
      />
    </>
  );
}

export function DistributionsWidget({ scope, title, wide = false }: WidgetProps) {
  const query = useWidget('distributions', scope);
  return (
    <WidgetCard title={title ?? 'Rating distributions'} query={query} wide={wide}>
      {(data) => <DistributionsChart data={data} />}
    </WidgetCard>
  );
}

export function ScatterWidget({ scope, title, wide = false }: WidgetProps) {
  const query = useWidget('scatter', scope);
  const tokens = useChartTokens();
  const navigate = useNavigate();
  const links = useEntryLinks();
  const points = query.data?.points;
  const option = useMemo(() => scatterOption(points ?? [], tokens), [points, tokens]);
  const onEvents = useMemo(
    () => ({
      click: (params: unknown) => {
        const index = (params as { dataIndex?: number }).dataIndex;
        const item = index === undefined ? undefined : points?.[index];
        if (item && links) {
          void navigate(`/entries/${item.entry_id}`);
        }
      },
    }),
    [points, navigate, links],
  );
  return (
    <WidgetCard title={title ?? 'Quality vs enjoyment'} query={query} wide={wide}>
      {(data) => (
        <>
          {data.excluded_unsplit > 0 && (
            <p className="dash-note muted">
              {data.excluded_unsplit} unsplit left out (split them on the entry page)
            </p>
          )}
          {data.points.length === 0 ? (
            <p className="muted">No ratings split into quality and enjoyment yet.</p>
          ) : (
            <>
              <EChart
                option={option}
                tokens={tokens}
                label="Quality vs enjoyment scatter; hover a point for the entry, click to open it"
                onEvents={onEvents}
              />
              <DataTable
                caption="Quality and enjoyment per entry"
                head={['Title', 'Quality', 'Enjoyment']}
                rows={data.points.map((p) => [
                  itemLabel(p),
                  formatNumber(p.quality ?? 0),
                  formatNumber(p.enjoyment ?? 0),
                ])}
              />
            </>
          )}
        </>
      )}
    </WidgetCard>
  );
}

export function HallOfFameWidget({ scope, title, wide = true }: WidgetProps) {
  const query = useWidget('hall-of-fame', scope);
  return (
    <WidgetCard title={title ?? 'Hall of fame'} query={query} wide={wide}>
      {(data) => (
        <div className="dash-hof">
          <div>
            <h3>🏆 All-time list</h3>
            <ItemTiles
              items={data.all_time}
              medium={scope.medium}
              ranked
              empty="The all-time list is empty."
            />
          </div>
          <div>
            <h3>❤️ Favourites by period</h3>
            {data.favourites_by_period.length === 0 && (
              <p className="muted">No favourites in this scope.</p>
            )}
            {data.favourites_by_period.map((group) => (
              <section key={group.period_id} aria-label={`Favourites ${group.period_name}`}>
                {/* Open at first, foldable like the library's groups (S17.8, round 2). */}
                <details className="dash-fold" open>
                  <summary>
                    <h4>
                      {group.period_name} · {group.items.length}
                    </h4>
                  </summary>
                  <ItemTiles items={group.items} medium={scope.medium} empty="" />
                </details>
              </section>
            ))}
          </div>
        </div>
      )}
    </WidgetCard>
  );
}

export function TopByYearWidget({ scope, title, wide = true }: WidgetProps) {
  const query = useWidget('top-by-year', scope);
  return (
    <WidgetCard title={title ?? 'Top per release year'} query={query} wide={wide}>
      {(data) =>
        data.years.length === 0 ? (
          <p className="muted">Nothing {PLAYED_VERB[scope.medium]} in this scope yet.</p>
        ) : (
          <div className="dash-years">
            {[...data.years].reverse().map((year) => (
              <div key={year.year} className="dash-year">
                <h3>{year.year}</h3>
                <ItemTiles items={year.items} medium={scope.medium} ranked empty="" />
              </div>
            ))}
          </div>
        )
      }
    </WidgetCard>
  );
}
