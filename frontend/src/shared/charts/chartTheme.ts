// Chart colours come from the design tokens (theme.css), so charts follow the dark / light theme.

export interface ChartTokens {
  readonly surface: string;
  readonly text: string;
  readonly textMuted: string;
  readonly grid: string;
  readonly axis: string;
  /** Categorical slots in their fixed order (never cycled, never re-ordered by rank). */
  readonly series: readonly string[];
}

/** The dark defaults, used when a token can't be read (e.g. tests without the stylesheet). */
export const FALLBACK_TOKENS: ChartTokens = {
  surface: '#1a1d23',
  text: '#e7e9ec',
  textMuted: '#9aa2ad',
  grid: '#30343c',
  axis: '#474b53',
  series: ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b'],
};

const SERIES_VARS = ['--series-1', '--series-2', '--series-3', '--series-4', '--series-5'];

/** Read the tokens from computed CSS variables; missing ones fall back to the dark defaults. */
export function readChartTokens(read: (name: string) => string): ChartTokens {
  const pick = (name: string, fallback: string) => read(name).trim() || fallback;
  return {
    surface: pick('--surface', FALLBACK_TOKENS.surface),
    text: pick('--text', FALLBACK_TOKENS.text),
    textMuted: pick('--text-muted', FALLBACK_TOKENS.textMuted),
    grid: pick('--chart-grid', FALLBACK_TOKENS.grid),
    axis: pick('--chart-axis', FALLBACK_TOKENS.axis),
    series: SERIES_VARS.map((name, i) => pick(name, FALLBACK_TOKENS.series[i] ?? '')),
  };
}

/** An ECharts theme object: recessive axes and grid, text inks for labels, the series order. */
export function echartsTheme(tokens: ChartTokens): Record<string, unknown> {
  const axis = {
    axisLine: { lineStyle: { color: tokens.axis } },
    axisTick: { lineStyle: { color: tokens.axis } },
    axisLabel: { color: tokens.textMuted },
    splitLine: { lineStyle: { color: tokens.grid } },
    nameTextStyle: { color: tokens.textMuted },
  };
  return {
    color: [...tokens.series],
    backgroundColor: 'transparent',
    textStyle: { color: tokens.text, fontFamily: 'inherit' },
    legend: { textStyle: { color: tokens.textMuted } },
    tooltip: {
      backgroundColor: tokens.surface,
      borderColor: tokens.axis,
      textStyle: { color: tokens.text },
    },
    categoryAxis: axis,
    valueAxis: axis,
  };
}
