// Background jobs (README §3): start one, then poll GET /api/jobs/{id} until it ends.
import { useMutation } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';

import { apiRequest, type JobOut, type JobStarted } from './client.ts';

export const JOB_POLL_MS = 1000;

export function isFinished(job: JobOut): boolean {
  return job.status === 'succeeded' || job.status === 'failed';
}

/** A job that ended as `failed`; its message is the job's. */
export class JobFailedError extends Error {
  readonly job: JobOut;

  constructor(job: JobOut) {
    super(job.message ?? 'The job failed.');
    this.name = 'JobFailedError';
    this.job = job;
  }
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(signal.reason as Error);
      return;
    }
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener(
      'abort',
      () => {
        clearTimeout(timer);
        reject(signal.reason as Error);
      },
      { once: true },
    );
  });
}

export interface WaitOptions {
  readonly signal?: AbortSignal;
  readonly intervalMs?: number;
  readonly onUpdate?: (job: JobOut) => void;
}

/** Poll a job until it ends. Resolves with a succeeded job; a failed one throws `JobFailedError`. */
export async function waitForJob(jobId: string, options: WaitOptions = {}): Promise<JobOut> {
  const { signal, intervalMs = JOB_POLL_MS, onUpdate } = options;
  for (;;) {
    const job = await apiRequest('get', '/api/jobs/{job_id}', {
      params: { job_id: jobId },
      signal,
    });
    onUpdate?.(job);
    if (job.status === 'failed') {
      throw new JobFailedError(job);
    }
    if (job.status === 'succeeded') {
      return job;
    }
    await sleep(intervalMs, signal);
  }
}

/**
 * Starts a job and waits for it. `job` is the latest poll (for progress); `onDone` runs after the
 * job ended, whether it succeeded or failed. Polling stops when the component unmounts.
 */
export function useJobTask(onDone?: () => unknown) {
  const [job, setJob] = useState<JobOut | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      controller.current?.abort();
    },
    [],
  );
  const mutation = useMutation({
    mutationFn: async (start: () => Promise<JobStarted>) => {
      controller.current?.abort();
      const current = new AbortController();
      controller.current = current;
      setJob(null);
      const { job_id: jobId } = await start();
      return waitForJob(jobId, { signal: current.signal, onUpdate: setJob });
    },
    onSettled: onDone,
  });
  return {
    run: mutation.mutate,
    job,
    result: mutation.data ?? null,
    running: mutation.isPending,
    error: mutation.error,
    reset: () => {
      mutation.reset();
      setJob(null);
    },
  };
}
