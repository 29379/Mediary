import { describe, expect, it } from 'vitest';

import { parseImportReport, totalsLine } from './importReport.ts';

describe('parseImportReport', () => {
  it('reads an ImportReport job result', () => {
    const report = parseImportReport({
      importer: 'steam_owned',
      dry_run: true,
      read: 120,
      created: 3,
      updated: 40,
      skipped: 77,
      warnings: ['Portal: no cover'],
      over_cap: [{ list_name: '❤️ 2023 (game)', count: 12, cap: 10 }],
      unmatched: [{ row: '2025!A14', title: 'Halo 3', reason: 'no match' }],
      counts: { 'copies added': 3, broken: 'x' },
    });
    expect(report).toEqual({
      importer: 'steam_owned',
      dryRun: true,
      read: 120,
      created: 3,
      updated: 40,
      skipped: 77,
      counts: [['copies added', 3]],
      warnings: ['Portal: no cover'],
      overCap: [{ list_name: '❤️ 2023 (game)', count: 12, cap: 10 }],
      unmatched: [{ row: '2025!A14', title: 'Halo 3', reason: 'no match' }],
    });
    expect(report && totalsLine(report)).toBe('read 120, created 3, updated 40, skipped 77');
  });

  it('refuses anything that is not a report', () => {
    expect(parseImportReport(null)).toBeNull();
    expect(parseImportReport({ read: 3 })).toBeNull();
  });

  it('fills missing fields with empty values', () => {
    expect(parseImportReport({ importer: 'hltb' })).toMatchObject({
      dryRun: false,
      read: 0,
      counts: [],
      warnings: [],
      overCap: [],
      unmatched: [],
    });
  });
});
