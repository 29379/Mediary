import { useMemo, useState, type ReactNode } from 'react';

import type { SideStats } from '../../shared/api/client.ts';
import {
  DataTable,
  EChart,
  useChartTokens,
  type ChartTokens,
  type TableCell,
} from '../../shared/charts/index.ts';
import { useIsPhone } from '../../shared/ui/useMediaQuery.ts';
import { NONE } from '../library/index.ts';
import { ExplorerSection } from './ExplorerSection.tsx';
import {
  chartSubjects,
  differenceOption,
  distributionOption,
  distributionShares,
  fmt,
  groupDifferenceRows,
  meanMedianOption,
  perspectiveName,
  perspectiveRows,
  percent,
  progressionOption,
  sdOption,
  sourceDifferenceRows,
  trendOption,
  trendSeries,
  type DifferenceRow,
} from './panelCharts.ts';
import { questionTable } from './questions.ts';

interface Table {
  readonly head: readonly string[];
  readonly rows: readonly (readonly TableCell[])[];
}

function ChartCard({
  number,
  title,
  option,
  table,
  height,
  wide = false,
  note,
}: {
  number: number;
  title: string;
  option: Record<string, unknown>;
  table: Table;
  height?: number;
  wide?: boolean;
  note?: ReactNode;
}) {
  const tokens = useChartTokens();
  const heading = `${String(number)}. ${title}`;
  return (
    <section className={wide ? 'side-card side-card-wide' : 'side-card'} aria-label={heading}>
      <h3>{heading}</h3>
      {note}
      <EChart option={option} tokens={tokens} label={title} height={height} />
      <DataTable caption={title} head={table.head} rows={table.rows} />
    </section>
  );
}

function QualityChecks({ stats }: { stats: SideStats }) {
  const q = stats.quality;
  return (
    <section className="side-section" aria-label="Quality checks">
      <h2>Quality checks</h2>
      <dl className="side-checks">
        <div>
          <dt>Rated items</dt>
          <dd>{q.rated_items}</dd>
        </div>
        <div>
          <dt>Not rated</dt>
          <dd>{q.unrated_items}</dd>
        </div>
        <div className={q.unknown_category_items > 0 ? 'side-check-warn' : undefined}>
          <dt>Unknown category</dt>
          <dd>
            {q.unknown_category_items > 0 && <span aria-hidden="true">⚠ </span>}
            {q.unknown_category_items}
          </dd>
        </div>
        <div className={q.empty_subjects > 0 ? 'side-check-warn' : undefined}>
          <dt>Subjects without items</dt>
          <dd>
            {q.empty_subjects > 0 && <span aria-hidden="true">⚠ </span>}
            {q.empty_subjects}
          </dd>
        </div>
      </dl>
      {q.unknown_categories.length > 0 && (
        <p className="muted">
          Not in the dictionary (shown as “?”): {q.unknown_categories.join(', ')}
        </p>
      )}
    </section>
  );
}

function StatisticsTable({
  stats,
  selectedSubject,
}: {
  stats: SideStats;
  selectedSubject: string | null;
}) {
  const [index, setIndex] = useState(stats.perspectives.length - 1);
  const perspective = stats.perspectives[index] ?? stats.perspectives[0];
  if (!perspective) {
    return null;
  }
  const rows = perspectiveRows(stats, stats.perspectives.indexOf(perspective));
  return (
    <section className="side-section" aria-label="Statistics">
      <div className="side-section-head">
        <h2>Statistics</h2>
        <div className="side-toggle" role="group" aria-label="Perspective">
          {stats.perspectives.map((p, i) => (
            <button
              key={p.perspective.key}
              type="button"
              className={i === index ? 'active' : undefined}
              aria-pressed={i === index}
              onClick={() => {
                setIndex(i);
              }}
            >
              {perspectiveName(p.perspective)}
            </button>
          ))}
        </div>
      </div>
      <div className="side-scroll">
        <table className="side-table">
          <caption className="visually-hidden">
            Statistics per subject, {perspectiveName(perspective.perspective)}
          </caption>
          <thead>
            <tr>
              {[
                'Subject',
                'n',
                'Mean',
                'Median',
                'Q1',
                'Q3',
                'SD',
                'SE',
                'Min',
                'Max',
                '% top',
                '% bottom',
                '±2 SE range',
              ].map((h) => (
                <th key={h} scope="col">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {stats.subjects.map((subject) => {
              const row = rows.get(subject.id);
              const marks = [
                row?.near_highest ? '≈ highest' : '',
                row?.near_lowest ? '≈ lowest' : '',
              ].filter(Boolean);
              return (
                <tr
                  key={subject.id}
                  className={subject.id === selectedSubject ? 'side-row-selected' : undefined}
                  aria-current={subject.id === selectedSubject ? 'true' : undefined}
                >
                  <th scope="row">
                    {subject.label}
                    {row?.small_sample && <span title="Small sample, left out of rankings">*</span>}
                  </th>
                  <td>{row?.n ?? 0}</td>
                  <td>
                    {fmt(row?.mean)}
                    {marks.length > 0 && <span className="side-mark"> {marks.join(', ')}</span>}
                  </td>
                  <td>{fmt(row?.median)}</td>
                  <td>{fmt(row?.q1)}</td>
                  <td>{fmt(row?.q3)}</td>
                  <td>{fmt(row?.sd)}</td>
                  <td>{fmt(row?.se)}</td>
                  <td>{row?.min ?? NONE}</td>
                  <td>{row?.max ?? NONE}</td>
                  <td>{percent(row?.share_top)}</td>
                  <td>{percent(row?.share_bottom)}</td>
                  <td>
                    {row?.ci_low === null || row?.ci_low === undefined
                      ? NONE
                      : `${fmt(row.ci_low)} – ${fmt(row.ci_high)}`}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="muted side-footnote">
        * n &lt; {stats.parameters.small_sample_n}: left out of the rankings. Highest mean{' '}
        {fmt(perspective.highest)} (SE {fmt(perspective.highest_se)}), lowest{' '}
        {fmt(perspective.lowest)} (SE {fmt(perspective.lowest_se)}); “≈” = within 2 × the combined
        SE.
      </p>
    </section>
  );
}

function QuestionTable({ stats }: { stats: SideStats }) {
  const table = useMemo(() => questionTable(stats), [stats]);
  return (
    <section className="side-section" aria-label="Questions">
      <h2>Questions</h2>
      <div className="side-scroll">
        <table className="side-table side-questions">
          <caption className="visually-hidden">Answers per perspective</caption>
          <thead>
            <tr>
              {table.head.map((h, i) => (
                <th key={i} scope="col">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map(([label, ...cells]) => (
              <tr key={label}>
                <th scope="row">{label}</th>
                {cells.map((cell, i) => (
                  <td key={i}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="side-counts">
        {table.counts.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function differenceTable(rows: readonly DifferenceRow[], a: string, b: string): Table {
  return {
    head: ['Subject', `n ${a}`, `n ${b}`, `Mean ${a}`, `Mean ${b}`, 'Difference', '± margin', ''],
    rows: rows.map((row) => [
      row.label,
      row.nA,
      row.nB,
      fmt(row.meanA),
      fmt(row.meanB),
      fmt(row.difference),
      fmt(row.margin),
      row.clear === null ? NONE : row.clear ? 'clear' : 'within margin',
    ]),
  };
}

function buildCharts(stats: SideStats, tokens: ChartTokens, columns: number) {
  const subjects = chartSubjects(stats);
  const cards: {
    number: number;
    title: string;
    option: Record<string, unknown>;
    table: Table;
    height?: number;
    wide?: boolean;
  }[] = [];
  stats.perspectives.forEach((p, i) => {
    const rows = perspectiveRows(stats, i);
    cards.push({
      number: 1 + i,
      title: `Mean and median: ${perspectiveName(p.perspective)}`,
      option: meanMedianOption(stats, i, tokens),
      table: {
        head: ['Subject', 'n', 'Mean', 'Median'],
        rows: subjects.map((s) => {
          const row = rows.get(s.id);
          return [s.label, row?.n ?? 0, fmt(row?.mean), fmt(row?.median)];
        }),
      },
    });
  });
  stats.perspectives.forEach((p, i) => {
    const rows = perspectiveRows(stats, i);
    cards.push({
      number: 4 + i,
      title: `Rating distribution: ${perspectiveName(p.perspective)}`,
      option: distributionOption(stats, i, tokens),
      table: {
        head: ['Subject', ...stats.rating_values.map((v) => `${String(v)} (%)`)],
        rows: subjects.map((s) => [
          s.label,
          ...distributionShares(rows.get(s.id)).map((share) => fmt(share, 0)),
        ]),
      },
    });
  });
  cards.push({
    number: 7,
    title: 'Standard deviation',
    option: sdOption(stats, tokens),
    table: {
      head: ['Subject', ...stats.perspectives.map((p) => perspectiveName(p.perspective))],
      rows: subjects.map((s) => [
        s.label,
        ...stats.perspectives.map((_p, i) => fmt(perspectiveRows(stats, i).get(s.id)?.sd)),
      ]),
    },
  });
  const [first = 'First', second = 'Second'] = stats.groups;
  const [base = 'Base', dlc = 'DLC'] = stats.sources;
  const groupRows = groupDifferenceRows(stats);
  cards.push({
    number: 8,
    title: `${first} − ${second}`,
    option: differenceOption(groupRows, `${first} − ${second}`, tokens),
    table: differenceTable(groupRows, first, second),
  });
  const sourceRows = sourceDifferenceRows(stats);
  cards.push({
    number: 9,
    title: `${dlc} − ${base}`,
    option: differenceOption(sourceRows, `${dlc} − ${base}`, tokens),
    table: differenceTable(sourceRows, dlc, base),
  });
  stats.progression.forEach((series, i) => {
    const { option, height } = progressionOption(series, stats, tokens, columns);
    cards.push({
      number: 10 + i,
      title: `Progression: ${perspectiveName(series.perspective)}`,
      option,
      height,
      wide: true,
      table: {
        head: ['Subject', ...series.positions.map((pos) => `${(pos * 100).toFixed(0)}%`)],
        rows: series.lines.flatMap((line) => {
          const subject = subjects.find((s) => s.id === line.subject_id);
          return subject && line.enough
            ? [[subject.label, ...line.means.map((mean) => fmt(mean))]]
            : [];
        }),
      },
    });
  });
  const trends = trendSeries(stats);
  cards.push({
    number: 13,
    title: 'Trend slope',
    option: trendOption(stats, tokens),
    table: {
      head: ['Subject', ...trends.flatMap((t) => [`${t.name} slope`, `${t.name} r`])],
      rows: subjects.map((s, i) => [
        s.label,
        ...trends.flatMap((t) => [fmt(t.values[i]), fmt(t.r[i])]),
      ]),
    },
  });
  return cards;
}

function Charts({ stats }: { stats: SideStats }) {
  const tokens = useChartTokens();
  const isPhone = useIsPhone();
  const cards = useMemo(
    () => buildCharts(stats, tokens, isPhone ? 2 : 4),
    [stats, tokens, isPhone],
  );
  return (
    <section className="side-section" aria-label="Charts">
      <h2>Charts</h2>
      <p className="muted side-footnote">
        Bars within the margin of error are faded; * = small sample. Progression: the mean rating in
        a ±{(stats.parameters.window_half_width * 100).toFixed(0)} % window along the game.
      </p>
      <div className="side-grid">
        {cards.map((card) => (
          <ChartCard key={card.number} {...card} />
        ))}
      </div>
    </section>
  );
}

export function PanelView({
  datasetId,
  stats,
  subjectId,
  perspective,
  onExplore,
}: {
  datasetId: string;
  stats: SideStats;
  subjectId: string | null;
  perspective: string;
  onExplore: (subjectId: string, perspective: string) => void;
}) {
  if (stats.subjects.length === 0) {
    return <p className="muted">This dataset has no subjects yet. Add some under Data.</p>;
  }
  return (
    <>
      <QualityChecks stats={stats} />
      <StatisticsTable stats={stats} selectedSubject={subjectId} />
      <QuestionTable stats={stats} />
      <Charts stats={stats} />
      <ExplorerSection
        datasetId={datasetId}
        stats={stats}
        subjectId={subjectId}
        perspective={perspective}
        onChange={onExplore}
      />
    </>
  );
}
