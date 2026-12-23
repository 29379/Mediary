import { describe, expect, it } from 'vitest';

import { FALLBACK_TOKENS, echartsTheme, readChartTokens } from '../../shared/charts/index.ts';
import {
  countsOption,
  distributionsOption,
  escapeHtml,
  jitter,
  scatterOption,
  statusColor,
} from './chartOptions.ts';
import {
  NOITA,
  PERIODS,
  countsOut,
  distributionsOut,
  scatterOut,
} from './__fixtures__/dashboards.ts';
import { modeLabel, playedChoices, releaseChoices } from './scope.ts';

const tokens = FALLBACK_TOKENS;

describe('countsOption', () => {
  it('stacks one series per present status, each in its own fixed colour', () => {
    // Played mode has no Backlog series: a Backlog session has no PERIOD (stage 30).
    const played = countsOption(countsOut('played').rows, tokens);
    expect(played.xAxis.data).toEqual(['2025', '2026']);
    expect(played.series.map((s) => s.name)).toEqual(['Finished', 'Dropped', 'In progress']);
    expect(played.series[0]?.data).toEqual([12, 3]);
    const option = countsOption(countsOut('release').rows, tokens);
    expect(option.series.map((s) => s.name)).toEqual(['Finished', 'Dropped', 'Backlog']);
    // Paused and In progress are absent, but Backlog keeps its own slot (colour follows the
    // status, not its rank).
    expect(option.series[2]?.itemStyle.color).toBe(statusColor(tokens, 'backlog'));
    expect(statusColor(tokens, 'backlog')).toBe(tokens.series[4]);
    expect(option.series.every((s) => s.stack === 'status')).toBe(true);
  });
});

describe('distributionsOption', () => {
  it('has a quality and an enjoyment series over the half-star buckets', () => {
    const option = distributionsOption(distributionsOut('played'), tokens);
    expect(option.xAxis.data[0]).toBe('0.5★');
    expect(option.series.map((s) => s.name)).toEqual(['Quality', 'Enjoyment']);
    expect(option.series[0]?.data.at(-1)).toBe(3);
    expect(option.series[1]?.itemStyle.color).toBe(tokens.series[1]);
  });
});

describe('scatterOption', () => {
  it('plots quality vs enjoyment near the half-star spot, indexed for the click', () => {
    const points = scatterOut('played').points;
    const option = scatterOption(points, tokens);
    const data = option.series[0]?.data ?? [];
    expect(data).toHaveLength(3);
    const [x, y, index] = data[2] ?? [];
    expect(index).toBe(2);
    expect(Math.abs((x ?? 0) - 3)).toBeLessThanOrEqual(0.15);
    expect(Math.abs((y ?? 0) - 4)).toBeLessThanOrEqual(0.15);
  });

  it('escapes titles in the tooltip', () => {
    const option = scatterOption([NOITA], tokens);
    const html = option.tooltip.formatter({ dataIndex: 0 });
    expect(html).toContain('Noita &#60;beta&#62; (2019)');
    expect(html).toContain('Quality 3★ · Enjoyment 4★');
  });
});

describe('helpers', () => {
  it('jitters stably within the spread', () => {
    expect(jitter('abc', 1)).toBe(jitter('abc', 1));
    expect(jitter('abc', 1)).not.toBe(jitter('abc', 2));
    for (const id of ['a', 'bb', 'ccc', 'some-uuid']) {
      expect(Math.abs(jitter(id, 1))).toBeLessThanOrEqual(0.15);
    }
  });

  it('escapes HTML', () => {
    expect(escapeHtml(`<a href="x">&'`)).toBe('&#60;a href=&#34;x&#34;&#62;&#38;&#39;');
  });

  it('reads tokens from CSS variables with the dark fallback', () => {
    const read = (name: string) => (name === '--series-1' ? ' #123456 ' : '');
    const read_tokens = readChartTokens(read);
    expect(read_tokens.series[0]).toBe('#123456');
    expect(read_tokens.series[1]).toBe(FALLBACK_TOKENS.series[1]);
    expect(read_tokens.surface).toBe(FALLBACK_TOKENS.surface);
    expect(echartsTheme(read_tokens).color).toEqual(read_tokens.series);
  });

  it('names the played period after the medium (round 4, S26)', () => {
    expect(modeLabel('played', 'game')).toBe('Period played');
    expect(modeLabel('played', 'film')).toBe('Period watched');
    expect(modeLabel('played', 'tv')).toBe('Period watched');
    expect(modeLabel('played', 'book')).toBe('Period read');
    expect(modeLabel('played', 'album')).toBe('Period listened');
    expect(modeLabel('release', 'film')).toBe('Release year');
  });

  it('lists periods newest first and release years from the count rows', () => {
    expect(playedChoices(PERIODS).map((c) => c.label)).toEqual(['2026', '2025', 'Childhood']);
    expect(releaseChoices(countsOut('release').rows)).toEqual([
      { value: '2023', label: '2023' },
      { value: '2019', label: '2019' },
    ]);
  });
});
