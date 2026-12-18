// Pure ECharts option builders for the boss panel's 14 charts (README §10). Charts show only
// subjects with items (`has_items`), like the sheet's chart data. Colours come from the tokens:
// perspectives keep their slot in `stats.perspectives` order, rating values use the ordinal ramp.
import type {
  SideExplorer,
  SidePerspective,
  SideStats,
  SideSummaryStats,
} from '../../shared/api/client.ts';
import type { ChartTokens } from '../../shared/charts/index.ts';
import { NONE } from '../library/index.ts';

type SubjectRef = SideStats['subjects'][number];
type ProgressionSeries = SideStats['progression'][number];

const BAR_RADIUS = 4;
/** Bars whose difference is within the margin of error are drawn faded (the table says so too). */
export const WITHIN_MARGIN_OPACITY = 0.45;

export function fmt(value: number | null | undefined, digits = 2): string {
  return value === null || value === undefined ? NONE : value.toFixed(digits);
}

export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? NONE : `${(value * 100).toFixed(0)} %`;
}

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${String(c.charCodeAt(0))};`);
}

/** "All" or the group label as imported. */
export function perspectiveName(perspective: SidePerspective): string {
  return perspective.group ?? 'All';
}

export function chartSubjects(stats: SideStats): SubjectRef[] {
  return stats.subjects.filter((subject) => subject.has_items);
}

export function subjectNames(stats: SideStats): Map<string, string> {
  return new Map(stats.subjects.map((subject) => [subject.id, subject.label]));
}

/** A subject's statistics in one perspective, by subject id. */
export function perspectiveRows(stats: SideStats, index: number): Map<string, SideSummaryStats> {
  return new Map((stats.perspectives[index]?.rows ?? []).map((row) => [row.subject_id, row.stats]));
}

/** The short label, with `*` when the sample is below the threshold (README §10). */
export function axisLabel(subject: SubjectRef, row: SideSummaryStats | undefined): string {
  return row?.small_sample ? `${subject.short_label}*` : subject.short_label;
}

function tooltipBase(tokens: ChartTokens) {
  return { confine: true, borderColor: tokens.axis, valueFormatter: (v: unknown) => fmtUnknown(v) };
}

function fmtUnknown(value: unknown): string {
  return typeof value === 'number' ? fmt(value) : NONE;
}

function color(tokens: ChartTokens, slot: number): string {
  return tokens.series[slot] ?? tokens.textMuted;
}

function bar(name: string, fill: string, data: unknown[], stack?: string) {
  return {
    name,
    type: 'bar',
    stack,
    barMaxWidth: 22,
    barGap: '15%',
    data,
    itemStyle: { color: fill, borderRadius: stack ? 0 : [BAR_RADIUS, BAR_RADIUS, 0, 0] },
  };
}

const GRID = { left: 40, right: 12, top: 36, bottom: 28, containLabel: true };

/** Charts 1–3: mean and median per subject in one perspective. */
export function meanMedianOption(stats: SideStats, index: number, tokens: ChartTokens) {
  const subjects = chartSubjects(stats);
  const rows = perspectiveRows(stats, index);
  const values = stats.rating_values;
  return {
    grid: GRID,
    legend: { top: 0, data: ['Mean', 'Median'] },
    tooltip: { ...tooltipBase(tokens), trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: { type: 'category', data: subjects.map((s) => axisLabel(s, rows.get(s.id))) },
    yAxis: { type: 'value', min: 0, max: values.at(-1) ?? null, interval: 1 },
    series: [
      bar(
        'Mean',
        color(tokens, 0),
        subjects.map((s) => rows.get(s.id)?.mean ?? null),
      ),
      bar(
        'Median',
        color(tokens, 1),
        subjects.map((s) => rows.get(s.id)?.median ?? null),
      ),
    ],
  };
}

/** Share (0–100) of each rating value per subject; null when the subject has no rated items. */
export function distributionShares(row: SideSummaryStats | undefined): (number | null)[] {
  const counts = row?.distribution ?? [];
  const total = counts.reduce((sum, count) => sum + count, 0);
  return counts.map((count) => (total > 0 ? (count / total) * 100 : null));
}

/** Charts 4–6: 100 % stacked bars, one segment per rating value (ordinal ramp, low → high). */
export function distributionOption(stats: SideStats, index: number, tokens: ChartTokens) {
  const subjects = chartSubjects(stats);
  const rows = perspectiveRows(stats, index);
  const shares = subjects.map((s) => distributionShares(rows.get(s.id)));
  const names = stats.rating_values.map(String);
  return {
    grid: GRID,
    legend: { top: 0, data: names },
    tooltip: {
      ...tooltipBase(tokens),
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(0)} %` : NONE),
    },
    xAxis: { type: 'category', data: subjects.map((s) => axisLabel(s, rows.get(s.id))) },
    yAxis: { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value} %' } },
    series: names.map((name, i) => ({
      ...bar(
        name,
        tokens.ordinal[i] ?? tokens.ordinal.at(-1) ?? tokens.textMuted,
        shares.map((row) => row[i] ?? null),
        'distribution',
      ),
      itemStyle: {
        color: tokens.ordinal[i] ?? tokens.ordinal.at(-1) ?? tokens.textMuted,
        borderColor: tokens.surface,
        borderWidth: 1,
      },
    })),
  };
}

/** Chart 7: the standard deviation per subject, one series per perspective. */
export function sdOption(stats: SideStats, tokens: ChartTokens) {
  const subjects = chartSubjects(stats);
  const names = stats.perspectives.map((p) => perspectiveName(p.perspective));
  return {
    grid: GRID,
    legend: { top: 0, data: names },
    tooltip: { ...tooltipBase(tokens), trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: { type: 'category', data: subjects.map((s) => s.short_label) },
    yAxis: { type: 'value', min: 0 },
    series: stats.perspectives.map((_p, i) => {
      const rows = perspectiveRows(stats, i);
      return bar(
        names[i] ?? '',
        color(tokens, i),
        subjects.map((s) => rows.get(s.id)?.sd ?? null),
      );
    }),
  };
}

export interface DifferenceRow {
  readonly subjectId: string;
  readonly label: string;
  readonly nA: number;
  readonly nB: number;
  readonly meanA: number | null;
  readonly meanB: number | null;
  readonly difference: number | null;
  readonly margin: number | null;
  readonly clear: boolean | null;
  readonly smallSample: boolean;
}

/** Chart 8 rows: first group (Main) − second group (Optional). */
export function groupDifferenceRows(stats: SideStats): DifferenceRow[] {
  const byId = new Map(stats.group_comparison.map((row) => [row.subject_id, row]));
  return chartSubjects(stats).flatMap((subject) => {
    const row = byId.get(subject.id);
    return row
      ? [
          {
            subjectId: subject.id,
            label: row.small_sample ? `${subject.short_label}*` : subject.short_label,
            nA: row.n_first,
            nB: row.n_second,
            meanA: row.mean_first,
            meanB: row.mean_second,
            difference: row.difference,
            margin: row.margin,
            clear: row.clear,
            smallSample: row.small_sample,
          },
        ]
      : [];
  });
}

/** Chart 9 rows: second source (DLC) − first source (base game). */
export function sourceDifferenceRows(stats: SideStats): DifferenceRow[] {
  const byId = new Map(stats.source_comparison.map((row) => [row.subject_id, row]));
  return chartSubjects(stats).flatMap((subject) => {
    const row = byId.get(subject.id);
    return row
      ? [
          {
            subjectId: subject.id,
            label: row.small_sample ? `${subject.short_label}*` : subject.short_label,
            nA: row.n_dlc,
            nB: row.n_base,
            meanA: row.mean_dlc,
            meanB: row.mean_base,
            difference: row.difference,
            margin: row.margin,
            clear: row.clear,
            smallSample: row.small_sample,
          },
        ]
      : [];
  });
}

/** Charts 8–9: signed differences; bars within the margin of error are faded. */
export function differenceOption(
  rows: readonly DifferenceRow[],
  name: string,
  tokens: ChartTokens,
) {
  return {
    grid: { ...GRID, top: 16 },
    tooltip: {
      ...tooltipBase(tokens),
      trigger: 'item',
      formatter: (params: { dataIndex: number }) => {
        const row = rows[params.dataIndex];
        if (!row) {
          return '';
        }
        const verdict = row.clear === null ? '' : row.clear ? 'clear difference' : 'within margin';
        return [
          `<strong>${escapeHtml(row.label)}</strong>`,
          `${escapeHtml(name)}: ${fmt(row.difference)} (± ${fmt(row.margin)})`,
          verdict,
        ]
          .filter(Boolean)
          .join('<br/>');
      },
    },
    xAxis: { type: 'category', data: rows.map((row) => row.label) },
    yAxis: { type: 'value' },
    series: [
      {
        name,
        type: 'bar',
        barMaxWidth: 28,
        data: rows.map((row) => ({
          value: row.difference,
          itemStyle: {
            color: color(tokens, 0),
            opacity: row.clear === false ? WITHIN_MARGIN_OPACITY : 1,
            borderRadius:
              (row.difference ?? 0) >= 0
                ? [BAR_RADIUS, BAR_RADIUS, 0, 0]
                : [0, 0, BAR_RADIUS, BAR_RADIUS],
          },
        })),
      },
    ],
  };
}

export interface TrendSeries {
  readonly name: string;
  readonly slot: number;
  readonly values: (number | null)[];
  readonly r: (number | null)[];
}

/** Chart 13 series: each group, All, then All without DLC (in `stats.perspectives` slot order). */
export function trendSeries(stats: SideStats): TrendSeries[] {
  const subjects = chartSubjects(stats);
  const byId = new Map(stats.trends.map((row) => [row.subject_id, row]));
  const pick = (
    fit: (t: SideStats['trends'][number]) => { slope: number | null; r: number | null } | undefined,
  ) => ({
    values: subjects.map((s) => {
      const row = byId.get(s.id);
      return row ? (fit(row)?.slope ?? null) : null;
    }),
    r: subjects.map((s) => {
      const row = byId.get(s.id);
      return row ? (fit(row)?.r ?? null) : null;
    }),
  });
  const groups = stats.groups.map((group, i) => ({
    name: group,
    slot: i,
    ...pick((t) => t.groups[group]),
  }));
  return [
    ...groups,
    { name: 'All', slot: stats.groups.length, ...pick((t) => t.all) },
    { name: 'All without DLC', slot: stats.groups.length + 1, ...pick((t) => t.base) },
  ];
}

/** Chart 13: trend slope (rating change from the first to the last item) per subject. */
export function trendOption(stats: SideStats, tokens: ChartTokens) {
  const subjects = chartSubjects(stats);
  const series = trendSeries(stats);
  return {
    grid: GRID,
    legend: { top: 0, data: series.map((s) => s.name) },
    tooltip: { ...tooltipBase(tokens), trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: { type: 'category', data: subjects.map((s) => s.short_label) },
    yAxis: { type: 'value' },
    series: series.map((s) => bar(s.name, color(tokens, s.slot), s.values)),
  };
}

export const PROGRESSION_CELL_HEIGHT = 150;

/**
 * Charts 10–12: the windowed progression as small multiples, one panel per subject (more
 * subjects than categorical colours, so no multi-line chart). Returns the option and its height.
 */
export function progressionOption(
  series: ProgressionSeries,
  stats: SideStats,
  tokens: ChartTokens,
  columns: number,
) {
  const subjects = chartSubjects(stats);
  const lines = new Map(series.lines.map((line) => [line.subject_id, line]));
  const cols = Math.max(1, Math.min(columns, subjects.length));
  const rowCount = Math.ceil(subjects.length / cols);
  const width = 100 / cols;
  const cellHeight = PROGRESSION_CELL_HEIGHT;
  const values = stats.rating_values;
  const cell = (i: number) => ({ col: i % cols, row: Math.floor(i / cols) });
  return {
    height: rowCount * cellHeight,
    option: {
      title: subjects.map((subject, i) => {
        const line = lines.get(subject.id);
        const { col, row } = cell(i);
        const note = line?.enough ? '' : ` (n = ${String(line?.n ?? 0)}, too few)`;
        return {
          text: `${subject.short_label}${note}`,
          left: `${String(col * width + 2)}%`,
          top: row * cellHeight,
          textStyle: { fontSize: 12, fontWeight: 600, color: tokens.text },
        };
      }),
      grid: subjects.map((_subject, i) => {
        const { col, row } = cell(i);
        return {
          left: `${String(col * width + 2)}%`,
          width: `${String(width - 6)}%`,
          top: row * cellHeight + 26,
          height: cellHeight - 56,
          containLabel: false,
        };
      }),
      tooltip: {
        ...tooltipBase(tokens),
        trigger: 'axis',
        axisPointer: { type: 'line' },
      },
      xAxis: subjects.map((_subject, i) => ({
        type: 'value',
        gridIndex: i,
        min: 0,
        max: 100,
        interval: 50,
        axisLabel: { formatter: '{value}%' },
      })),
      yAxis: subjects.map((_subject, i) => ({
        type: 'value',
        gridIndex: i,
        min: values[0] ?? 0,
        max: values.at(-1) ?? null,
        splitNumber: 2,
      })),
      series: subjects.map((subject, i) => {
        const line = lines.get(subject.id);
        return {
          name: subject.short_label,
          type: 'line',
          xAxisIndex: i,
          yAxisIndex: i,
          showSymbol: false,
          connectNulls: false,
          lineStyle: { width: 2, color: color(tokens, 0) },
          itemStyle: { color: color(tokens, 0) },
          data: line?.enough
            ? series.positions.map((position, j) => [position * 100, line.means[j] ?? null])
            : [],
        };
      }),
    },
  };
}

/** Chart 14: one subject's ratings in PLAY ORDER (dots) and the moving average (line). */
export function explorerOption(explorer: SideExplorer, stats: SideStats, tokens: ChartTokens) {
  const points = explorer.points;
  const values = stats.rating_values;
  return {
    grid: GRID,
    legend: { top: 0, data: ['Rating', 'Moving average'] },
    tooltip: {
      ...tooltipBase(tokens),
      trigger: 'axis',
      formatter: (params: { dataIndex: number }[]) => {
        const point = points[params[0]?.dataIndex ?? -1];
        if (!point) {
          return '';
        }
        return [
          `<strong>${String(point.number)}. ${escapeHtml(point.name)}</strong>`,
          escapeHtml(point.category),
          `Rating ${String(point.rating)} · moving average ${fmt(point.moving_average)}`,
        ].join('<br/>');
      },
    },
    xAxis: {
      type: 'category',
      name: 'Play order',
      nameLocation: 'middle',
      nameGap: 24,
      data: points.map((point) => String(point.number)),
    },
    yAxis: { type: 'value', min: values[0] ?? 0, max: values.at(-1) ?? null, interval: 1 },
    series: [
      {
        name: 'Rating',
        type: 'scatter',
        symbolSize: 9,
        itemStyle: { color: color(tokens, 0), borderColor: tokens.surface, borderWidth: 1.5 },
        data: points.map((point) => point.rating),
      },
      {
        name: 'Moving average',
        type: 'line',
        showSymbol: false,
        lineStyle: { width: 2, color: color(tokens, 1) },
        itemStyle: { color: color(tokens, 1) },
        data: points.map((point) => point.moving_average),
      },
    ],
  };
}
