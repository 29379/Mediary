// Synthetic job records shaped by the generated schema types.
import type { JobOut } from '../client.ts';

export function makeJob(overrides: Partial<JobOut> = {}): JobOut {
  return {
    id: 'j-1',
    kind: 'cover:fetch',
    status: 'succeeded',
    progress: 1,
    message: null,
    result: {},
    created_at: '2026-12-17T10:00:00',
    updated_at: '2026-12-17T10:00:01',
    ...overrides,
  };
}

/** A 202 answer that started job `jobId`. */
export function jobStarted(jobId = 'j-1'): Response {
  return Response.json({ job_id: jobId }, { status: 202 });
}
