import { describe, expect, it } from 'vitest';

import type { TidySession } from '../../shared/api/client.ts';
import { startDraft, tidyBody, tidyOfMedium } from './tidyInfo.ts';

const ROW: TidySession = {
  session_id: 's-1',
  entry_id: 'e-1',
  medium: 'book',
  title: 'Dune',
  release_year: 1965,
  status: 'dropped',
  period_id: null,
  needs_period: true,
  unsplit: true,
  quality: 3.5,
  enjoyment: 3.5,
};

describe('tidyBody', () => {
  it('waits for a period on a row with nothing else to fix', () => {
    const row = { ...ROW, unsplit: false, quality: null, enjoyment: null };
    expect(tidyBody(row, startDraft(row))).toBeNull();
    expect(tidyBody(row, { ...startDraft(row), periodId: 'p-1' })).toEqual({
      confirm_split: false,
      period_id: 'p-1',
    });
  });

  it('confirms the ratings shown on an unsplit row, with the period when picked', () => {
    expect(tidyBody(ROW, startDraft(ROW))).toEqual({
      confirm_split: true,
      quality: 3.5,
      enjoyment: 3.5,
    });
    expect(tidyBody(ROW, { periodId: 'p-2', quality: 4, enjoyment: null })).toEqual({
      confirm_split: true,
      period_id: 'p-2',
      quality: 4,
    });
  });
});

describe('tidyOfMedium', () => {
  it('filters by medium', () => {
    expect(tidyOfMedium([ROW], 'all')).toEqual([ROW]);
    expect(tidyOfMedium([ROW], 'game')).toEqual([]);
  });
});
