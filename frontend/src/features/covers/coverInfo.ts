// Labels and job-result readers for the cover screens (pure).
import type { CoverOut, JobOut, Schemas } from '../../shared/api/client.ts';

export type CropMethod = Schemas['CropMethod'];

export const METHOD_LABELS: Record<CropMethod, string> = {
  none: 'resized only',
  face: 'auto (face)',
  saliency: 'auto (saliency)',
  entropy: 'auto (entropy)',
  manual: 'manual',
};

/** "steam · 2026-12-16 · auto (saliency)" */
export function coverMeta(cover: CoverOut): string {
  return [cover.source, cover.fetched_at.slice(0, 10), METHOD_LABELS[cover.method]].join(' · ');
}

export function currentCover(covers: readonly CoverOut[]): CoverOut | null {
  return covers.find((cover) => cover.current && !cover.rejected) ?? null;
}

/** What a cover job did; the label of the action decides the message. */
export type CoverJobKind = 'fetch' | 'choose' | 'upload' | 'crop' | 'autocrop';

function resultField(job: JobOut, key: string): string | null {
  const value = job.result?.[key];
  return typeof value === 'string' ? value : null;
}

/** The cover a finished job made current, if it says so. */
export function resultCoverId(job: JobOut): string | null {
  return resultField(job, 'cover_id');
}

const DONE_MESSAGES: Record<CoverJobKind, string> = {
  fetch: 'Fetched a new cover.',
  choose: 'The chosen image is now the cover.',
  upload: 'Uploaded. It was cropped automatically; crop it by hand if needed.',
  crop: 'Cropped.',
  autocrop: 'Cropped automatically again.',
};

/** The message after a succeeded job; a re-fetch with nothing new left says so. */
export function jobNotice(kind: CoverJobKind, job: JobOut): string {
  if (kind === 'fetch' && resultField(job, 'status') === 'exhausted') {
    return resultField(job, 'message') ?? 'No new cover candidate left; the cover is unchanged.';
  }
  return DONE_MESSAGES[kind];
}

/** The first image among pasted or dropped files. */
export function firstImage(files: FileList | readonly File[] | null | undefined): File | null {
  return Array.from(files ?? []).find((file) => file.type.startsWith('image/')) ?? null;
}
