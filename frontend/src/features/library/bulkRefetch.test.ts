import { describe, expect, it } from 'vitest';

import { makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import { refetchSummary, summaryLine } from './bulkRefetch.ts';

describe('refetchSummary', () => {
  it('counts the outcomes and keeps each message', () => {
    const summary = refetchSummary(
      makeJob({
        result: {
          fetched: 1,
          exhausted: 1,
          failed: 0,
          entries: [
            { entry_id: 'e-1', status: 'fetched', message: null, cover_id: 'c-1', warnings: [] },
            { entry_id: 'e-2', status: 'exhausted', message: 'Nothing new.', cover_id: null },
          ],
        },
      }),
    );
    expect(summary.counts).toEqual({ fetched: 1, exhausted: 1, failed: 0, protected: 0 });
    expect(summary.entries[1]).toEqual({
      entryId: 'e-2',
      status: 'exhausted',
      message: 'Nothing new.',
    });
    expect(summaryLine(summary)).toBe('1 fetched, 1 exhausted, 0 failed');
  });

  it('names the protected entries a bulk job left alone (stage 48)', () => {
    const summary = refetchSummary(
      makeJob({
        result: {
          entries: [{ entry_id: 'e-1', status: 'protected', message: 'protected; unprotect it' }],
        },
      }),
    );
    expect(summary.entries[0]?.status).toBe('protected');
    expect(summaryLine(summary)).toBe('0 fetched, 0 exhausted, 0 failed, 1 protected');
  });

  it('copes with an empty or odd result', () => {
    expect(refetchSummary(makeJob({ result: null })).entries).toEqual([]);
    const odd = refetchSummary(
      makeJob({ result: { entries: [{ entry_id: 'e-3', status: 'weird' }] } }),
    );
    expect(odd.entries[0]?.status).toBe('failed');
  });
});
