import { describe, expect, it } from 'vitest';

import { DEFAULT_PATHS, rememberPath, storedPath } from './importSetup.ts';

describe('import paths', () => {
  it('start at the README defaults', () => {
    expect(storedPath('spreadsheet')).toBe('../local_files/Gaming backlog.xlsx');
    expect(storedPath('metacritic')).toBe('../local_files/exports/metacritic');
    expect(DEFAULT_PATHS.hltb).toBe('../local_files/exports/hltb');
  });

  it('remember the last path per importer', () => {
    rememberPath('hltb', 'C:\\saved\\hltb.html');
    expect(storedPath('hltb')).toBe('C:\\saved\\hltb.html');
    expect(storedPath('glitchwave')).toBe('../local_files/exports/glitchwave');
  });
});
