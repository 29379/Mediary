import { describe, expect, it } from 'vitest';

import { makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import { firstImage, jobNotice, resultCoverId } from './coverInfo.ts';

describe('coverInfo', () => {
  it('says why a re-fetch changed nothing', () => {
    const exhausted = makeJob({
      result: { status: 'exhausted', message: 'Every candidate was tried.', cover_id: null },
    });
    expect(jobNotice('fetch', exhausted)).toBe('Every candidate was tried.');
    expect(jobNotice('fetch', makeJob({ result: { status: 'fetched', cover_id: 'c-2' } }))).toBe(
      'Fetched a new cover.',
    );
    expect(jobNotice('crop', makeJob())).toBe('Cropped.');
  });

  it('reads the cover id of a job result', () => {
    expect(resultCoverId(makeJob({ result: { cover_id: 'c-9' } }))).toBe('c-9');
    expect(resultCoverId(makeJob({ result: null }))).toBeNull();
  });

  it('finds the first image among files', () => {
    const text = new File(['x'], 'a.txt', { type: 'text/plain' });
    const png = new File(['x'], 'b.png', { type: 'image/png' });
    expect(firstImage([text, png])).toBe(png);
    expect(firstImage([text])).toBeNull();
    expect(firstImage(null)).toBeNull();
  });
});
