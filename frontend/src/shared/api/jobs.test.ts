import { describe, expect, it } from 'vitest';

import { fakeApi } from './__fixtures__/fakeApi.ts';
import { makeJob } from './__fixtures__/jobs.ts';
import type { JobOut } from './client.ts';
import { JobFailedError, isFinished, waitForJob } from './jobs.ts';

describe('waitForJob', () => {
  it('polls until the job succeeds and reports each poll', async () => {
    const states: JobOut[] = [
      makeJob({ status: 'queued', progress: 0 }),
      makeJob({ status: 'running', progress: 0.5 }),
      makeJob({ result: { status: 'fetched' } }),
    ];
    let poll = 0;
    const { calls } = fakeApi({ 'GET /api/jobs/j-1': () => states[poll++] });
    const seen: number[] = [];

    const job = await waitForJob('j-1', {
      intervalMs: 1,
      onUpdate: (update) => seen.push(update.progress),
    });

    expect(job.result).toEqual({ status: 'fetched' });
    expect(seen).toEqual([0, 0.5, 1]);
    expect(calls).toHaveLength(3);
  });

  it('throws the job message when it fails', async () => {
    fakeApi({ 'GET /api/jobs/j-1': makeJob({ status: 'failed', message: 'no such image' }) });

    const error = await waitForJob('j-1').catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(JobFailedError);
    expect((error as Error).message).toBe('no such image');
  });

  it('stops when aborted', async () => {
    fakeApi({ 'GET /api/jobs/j-1': makeJob({ status: 'running' }) });
    const controller = new AbortController();

    const waiting = waitForJob('j-1', { signal: controller.signal, intervalMs: 50 });
    setTimeout(() => {
      controller.abort(new Error('gone'));
    }, 5);

    await expect(waiting).rejects.toThrow('gone');
  });

  it('isFinished', () => {
    expect(isFinished(makeJob({ status: 'running' }))).toBe(false);
    expect(isFinished(makeJob({ status: 'failed' }))).toBe(true);
  });
});
