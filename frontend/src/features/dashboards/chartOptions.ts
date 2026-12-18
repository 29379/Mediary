// Pure ECharts option builders for the preset widgets (README §6). Colours come from the tokens.
import type { CountRow, DashItem, DistributionsOut, Status } from '../../shared/api/client.ts';
import type { ChartTokens } from '../../shared/charts/index.ts';
import { STATUS_LABELS, formatNumber } from '../library/index.ts';

/** STATUSES in display order; each keeps its own series slot, whichever statuses are present. */
export const STATUS_ORDER: readonly Status[] = [
  'finished',
  'dropped',
  'in_progress',
  'paused',
  'backlog',
];

const BAR_RADIUS = 4;

export function statusColor(tokens: ChartTokens, status: Status): string {
  return tokens.series[STATUS_ORDER.indexOf(status)] ?? tokens.textMuted;
}

/** Statuses with at least one count in any row. */
export function presentStatuses(rows: readonly CountRow[]): Status[] {
  return STATUS_ORDER.filter((status) => rows.some((row) => (row.counts[status] ?? 0) > 0));
}

function tooltipBase(tokens: ChartTokens) {
  return { confine: true, borderColor: tokens.axis };
}

/** Stacked bars: one bar per PERIOD / release year, one segment per STATUS. */
export function countsOption(rows: readonly CountRow[], tokens: ChartTokens) {
  const statuses = presentStatuses(rows);
  return {
    grid: { left: 40, right: 12, top: 36, bottom: 48, containLabel: true },
    legend: { top: 0, data: statuses.map((status) => STATUS_LABELS[status]) },
    tooltip: { ...tooltipBase(tokens), trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: {
      type: 'category',
      data: rows.map((row) => row.label),
      axisLabel: { hideOverlap: true, rotate: rows.length > 12 ? 45 : 0 },
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: statuses.map((status, i) => ({
      name: STATUS_LABELS[status],
      type: 'bar',
      stack: 'status',
      barMaxWidth: 40,
      data: rows.map((row) => row.counts[status] ?? 0),
      itemStyle: {
        color: statusColor(tokens, status),
        borderColor: tokens.surface,
        borderWidth: 1,
        borderRadius: i === statuses.length - 1 ? [BAR_RADIUS, BAR_RADIUS, 0, 0] : 0,
      },
    })),
  };
}

/** Grouped bars: QUALITY and ENJOYMENT counts per half-star bucket. */
export function distributionsOption(data: DistributionsOut, tokens: ChartTokens) {
  const bar = (name: string, color: string, values: number[]) => ({
    name,
    type: 'bar',
    barMaxWidth: 18,
    barGap: '15%',
    data: values,
    itemStyle: { color, borderRadius: [BAR_RADIUS, BAR_RADIUS, 0, 0] },
  });
  return {
    grid: { left: 40, right: 12, top: 36, bottom: 32, containLabel: true },
    legend: { top: 0, data: ['Quality', 'Enjoyment'] },
    tooltip: { ...tooltipBase(tokens), trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: {
      type: 'category',
      name: 'Stars',
      nameLocation: 'middle',
      nameGap: 26,
      data: data.buckets.map((b) => `${formatNumber(b.stars)}★`),
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      bar(
        'Quality',
        tokens.series[0] ?? '',
        data.buckets.map((b) => b.quality),
      ),
      bar(
        'Enjoyment',
        tokens.series[1] ?? '',
        data.buckets.map((b) => b.enjoyment),
      ),
    ],
  };
}

/** A small, stable offset in [-spread, spread] from a string, so points on one half-star spot spread out. */
export function jitter(id: string, salt: number, spread = 0.15): number {
  let hash = salt * 2654435761;
  for (const char of id) {
    hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
  }
  return (((hash >>> 0) % 1001) / 1000 - 0.5) * 2 * spread;
}

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${String(c.charCodeAt(0))};`);
}

export function itemLabel(item: DashItem): string {
  return item.release_year === null ? item.title : `${item.title} (${String(item.release_year)})`;
}

/** Quality (x) vs enjoyment (y). Each point's last value is its index into `points`. */
export function scatterOption(points: readonly DashItem[], tokens: ChartTokens) {
  const axis = (name: string) => ({
    type: 'value',
    name,
    nameLocation: 'middle',
    nameGap: 28,
    min: 0,
    max: 5.5,
    interval: 1,
  });
  return {
    grid: { left: 40, right: 16, top: 16, bottom: 40, containLabel: true },
    tooltip: {
      ...tooltipBase(tokens),
      trigger: 'item',
      formatter: (params: { dataIndex: number }) => {
        const item = points[params.dataIndex];
        if (!item) {
          return '';
        }
        return [
          `<strong>${escapeHtml(itemLabel(item))}</strong>`,
          `Quality ${formatNumber(item.quality ?? 0)}★ · Enjoyment ${formatNumber(item.enjoyment ?? 0)}★`,
          item.period_name ? escapeHtml(item.period_name) : '',
          '<em>Click to open</em>',
        ]
          .filter(Boolean)
          .join('<br/>');
      },
    },
    xAxis: axis('Quality'),
    yAxis: axis('Enjoyment'),
    series: [
      {
        type: 'scatter',
        symbolSize: 10,
        cursor: 'pointer',
        itemStyle: { color: tokens.series[0], borderColor: tokens.surface, borderWidth: 1.5 },
        emphasis: { scale: 1.4 },
        data: points.map((item, i) => [
          (item.quality ?? 0) + jitter(item.entry_id + (item.session_id ?? ''), 1),
          (item.enjoyment ?? 0) + jitter(item.entry_id + (item.session_id ?? ''), 2),
          i,
        ]),
      },
    ],
  };
}
