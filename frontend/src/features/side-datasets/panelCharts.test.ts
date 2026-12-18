import { describe, expect, it } from 'vitest';

import { FALLBACK_TOKENS } from '../../shared/charts/index.ts';
import { ALPHA, ITEMS, STATS, item } from './__fixtures__/sideDatasets.ts';
import { parseImportResult } from './importResult.ts';
import { itemPatch } from './itemDraft.ts';
import { moveItem } from './itemOrder.ts';
import {
  WITHIN_MARGIN_OPACITY,
  differenceOption,
  distributionOption,
  distributionShares,
  groupDifferenceRows,
  meanMedianOption,
  progressionOption,
  sdOption,
  trendSeries,
} from './panelCharts.ts';
import { countText, questionTable } from './questions.ts';
import { summarise } from './summary.ts';

const tokens = FALLBACK_TOKENS;

interface Series {
  name: string;
  data: unknown[];
  itemStyle?: { color?: string };
}

describe('panel chart options', () => {
  it('charts only subjects with items and marks small samples with *', () => {
    const option = meanMedianOption(STATS, 2, tokens);
    expect(option.xAxis.data).toEqual(['AS', 'BR*']);
    expect((option.series as Series[]).map((s) => s.data)).toEqual([
      [4.25, 3],
      [4.5, 3],
    ]);
    expect(option.yAxis.max).toBe(6);
  });

  it('stacks rating shares with the ordinal ramp, low to high', () => {
    expect(distributionShares(STATS.perspectives[2]?.rows[1]?.stats)).toEqual([
      0, 25, 50, 25, 0, 0,
    ]);
    const option = distributionOption(STATS, 2, tokens);
    const series = option.series as Series[];
    expect(series.map((s) => s.name)).toEqual(['1', '2', '3', '4', '5', '6']);
    expect(series.map((s) => s.itemStyle?.color)).toEqual(tokens.ordinal);
    const alphaTotal = series.reduce((sum, s) => sum + Number(s.data[0]), 0);
    expect(alphaTotal).toBeCloseTo(100);
  });

  it('gives each perspective its own fixed slot', () => {
    const series = sdOption(STATS, tokens).series as Series[];
    expect(series.map((s) => s.name)).toEqual(['Główni', 'Opcjonalni', 'All']);
    expect(series.map((s) => s.itemStyle?.color)).toEqual(tokens.series.slice(0, 3));
  });

  it('fades differences within the margin of error', () => {
    const rows = groupDifferenceRows(STATS);
    expect(rows.map((r) => [r.label, r.difference])).toEqual([
      ['AS', 1.1],
      ['BR*', 0],
    ]);
    const data = (differenceOption(rows, 'x', tokens).series[0]?.data ?? []) as {
      itemStyle: { opacity: number };
    }[];
    expect(data.map((d) => d.itemStyle.opacity)).toEqual([1, WITHIN_MARGIN_OPACITY]);
  });

  it('lists trend series as groups, All, then All without DLC', () => {
    const series = trendSeries(STATS);
    expect(series.map((s) => [s.name, s.slot])).toEqual([
      ['Główni', 0],
      ['Opcjonalni', 1],
      ['All', 2],
      ['All without DLC', 3],
    ]);
    expect(series[0]?.values).toEqual([2, null]);
    expect(series[3]?.values).toEqual([1.1, -0.5]);
  });

  it('draws progression as small multiples, empty when the sample is too small', () => {
    const series = STATS.progression[2];
    if (!series) throw new Error('fixture');
    const { option, height } = progressionOption(series, STATS, tokens, 4);
    expect(option.grid).toHaveLength(2);
    expect(height).toBeGreaterThan(0);
    expect(option.series[0]?.data).toEqual([
      [0, 3.5],
      [50, 4],
      [100, 5],
    ]);
    expect(option.series[1]?.data).toEqual([]);
    expect(option.title[1]?.text).toBe('BR (n = 4, too few)');
  });
});

describe('question table', () => {
  it('formats rankings, exclusions and counts in English', () => {
    const table = questionTable(STATS);
    expect(table.head).toEqual(['', 'Główni', 'Opcjonalni', 'All']);
    expect(table.rows[0]).toEqual([
      'Highest mean',
      'Alpha Souls (4.25)',
      'Alpha Souls (4.25)',
      'Alpha Souls (4.25)',
    ]);
    expect(table.rows[4]?.[1]).toBe('Alpha Souls (1.50); within the margin: Beta Ring');
    expect(table.rows[5]?.[1]).toBe('–');
    expect(table.rows[6]).toEqual([
      'Left out (small sample)',
      'Beta Ring',
      'Beta Ring',
      'Beta Ring',
    ]);
    expect(table.counts[0]).toEqual(['Główni rated higher than Opcjonalni', '1 of 2 (clearly: 1)']);
    expect(table.counts[1]?.[0]).toBe('DLC rated higher than Podstawka');
    expect(countText({ compared: 0, higher: 0, clearly_higher: 0 })).toBe('nothing to compare');
  });
});

describe('helpers', () => {
  it('summarises a subject over rated items only', () => {
    const result = summarise(ITEMS, 1);
    expect(result.rated).toBe(3);
    expect(result.unrated).toBe(1);
    expect(result.mean).toBeCloseTo(11 / 3);
    expect(result.best.map((i) => i.name)).toEqual(['Twin Wardens']);
    expect(result.worst.map((i) => i.name)).toEqual(['Final Lord']);
    expect(summarise([], 1).mean).toBeNull();
  });

  it('moves items without touching the input', () => {
    const ids = ['a', 'b', 'c'];
    expect(moveItem(ids, 0, 2)).toEqual(['b', 'c', 'a']);
    expect(moveItem(ids, 2, 5)).toEqual(ids);
    expect(ids).toEqual(['a', 'b', 'c']);
  });

  it('patches only changed item fields and clears an emptied note', () => {
    const original = { ...item('i-9', 'Boss', 3, 0), note: 'old' };
    expect(itemPatch(original, { name: 'Boss', category: 'Main', rating: '5', note: '' })).toEqual({
      rating: 5,
      clear: ['note'],
    });
  });

  it('reads the import job result defensively', () => {
    expect(parseImportResult(null)).toBeNull();
    const result = parseImportResult({
      report: { read: 3, created: 1, skipped: 2, warnings: ['w'] },
      dataset_id: 'd-1',
      first_import: false,
      changes: [{ item_id: 'i', subject: ALPHA, item: 'x', field: 'rating', old: 1, new: 2 }],
    });
    expect(result?.report.read).toBe(3);
    expect(result?.datasetId).toBe('d-1');
    expect(result?.changes).toHaveLength(1);
  });
});
