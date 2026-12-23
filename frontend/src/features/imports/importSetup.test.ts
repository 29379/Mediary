import { describe, expect, it } from 'vitest';

import {
  DEFAULT_PATHS,
  rememberCsvChoice,
  rememberPath,
  storedCsvChoice,
  storedPath,
} from './importSetup.ts';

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

  it('remember the generic CSV file id and scale', () => {
    expect(storedCsvChoice()).toEqual({ fileId: '', scale: '0.5-5' });
    rememberCsvChoice('goodreads', '1-10');
    expect(storedCsvChoice()).toEqual({ fileId: 'goodreads', scale: '1-10' });
    window.localStorage.setItem('mediary.imports.csv.scale', '0-3');
    expect(storedCsvChoice().scale).toBe('0.5-5');
  });
});
