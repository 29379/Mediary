// TanStack Query hooks for covers: candidates, COVERS TO CHECK and the cover actions.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { apiRequest, apiUpload, type Medium } from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import { LIBRARY_KEY } from '../library/index.ts';
import type { Box } from './cropBox.ts';
import { jobNotice, resultCoverId, type CoverJobKind } from './coverInfo.ts';

export const TO_CHECK_KEY = ['covers', 'to-check'] as const;

export function candidatesKey(entryId: string): readonly unknown[] {
  return ['covers', 'candidates', entryId];
}

export function useCandidates(entryId: string) {
  return useQuery({
    queryKey: candidatesKey(entryId),
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/entries/{entry_id}/cover/candidates', {
        params: { entry_id: entryId },
        signal,
      }),
  });
}

export function useToCheck() {
  return useQuery({
    queryKey: TO_CHECK_KEY,
    queryFn: ({ signal }) => apiRequest('get', '/api/covers/to-check', { signal }),
  });
}

/** An entry's MEDIUM (the queue items don't carry it; the crop ratio needs it). */
export function useEntryMedium(entryId: string) {
  return useQuery({
    queryKey: ['covers', 'entry-medium', entryId],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/entries/{entry_id}', { params: { entry_id: entryId }, signal }),
    select: (entry): Medium => entry.work.medium,
    staleTime: Infinity,
  });
}

export interface CoverActions {
  readonly fetch: () => void;
  readonly chooseUrl: (url: string) => void;
  readonly chooseCover: (coverId: string) => void;
  /** Upload or paste; `onCover` gets the new cover's id once the job is done. */
  readonly upload: (image: Blob, onCover?: (coverId: string) => void) => void;
  readonly crop: (coverId: string, box: Box, onDone?: () => void) => void;
  readonly autoCrop: (coverId: string) => void;
  readonly reject: (coverId: string) => void;
  /** No current cover: the TITLE TILE shows; nothing is rejected (stage 46). */
  readonly showTitleTile: () => void;
  readonly accept: (coverId: string) => void;
  readonly busy: boolean;
  /** "Working… 40 %" while a job runs. */
  readonly progress: string | null;
  /** What the last finished job did. */
  readonly notice: string | null;
  readonly error: Error | null;
  readonly clear: () => void;
}

/**
 * Every way to fix an entry's cover. Downloads and image work are jobs, polled until done.
 * Afterwards the library, the check queue, the candidates and `onChanged` (the caller's own
 * data, e.g. the entry) are refetched.
 */
export function useCoverActions(entryId: string, onChanged: () => unknown): CoverActions {
  const client = useQueryClient();
  const refresh = () =>
    Promise.all([
      onChanged(),
      ...[LIBRARY_KEY, TO_CHECK_KEY, candidatesKey(entryId)].map((queryKey) =>
        client.invalidateQueries({ queryKey: [...queryKey] }),
      ),
    ]);
  const job = useJobTask(refresh);
  const write = useMutation({
    mutationFn: (task: () => Promise<unknown>) => task(),
    onSettled: refresh,
  });
  const [kind, setKind] = useState<CoverJobKind>('fetch');
  const params = { entry_id: entryId };

  const start = (
    next: CoverJobKind,
    task: Parameters<typeof job.run>[0],
    onCover?: (coverId: string) => void,
  ) => {
    setKind(next);
    write.reset();
    job.run(task, {
      onSuccess: (finished) => {
        const coverId = resultCoverId(finished);
        if (coverId !== null) {
          onCover?.(coverId);
        }
      },
    });
  };
  const runWrite = (task: () => Promise<unknown>) => {
    job.reset();
    write.mutate(task);
  };

  const percent = job.job ? Math.round(job.job.progress * 100) : 0;
  return {
    fetch: () => {
      start('fetch', () => apiRequest('post', '/api/entries/{entry_id}/cover/fetch', { params }));
    },
    chooseUrl: (url) => {
      start('choose', () =>
        apiRequest('post', '/api/entries/{entry_id}/cover/choose', { params, body: { url } }),
      );
    },
    chooseCover: (coverId) => {
      start('choose', () =>
        apiRequest('post', '/api/entries/{entry_id}/cover/choose', {
          params,
          body: { cover_id: coverId },
        }),
      );
    },
    upload: (image, onCover) => {
      start(
        'upload',
        () => apiUpload('/api/entries/{entry_id}/cover/upload', params, image),
        onCover,
      );
    },
    crop: (coverId, box, onDone) => {
      start(
        'crop',
        () =>
          apiRequest('post', '/api/entries/{entry_id}/cover/recrop', {
            params,
            body: { cover_id: coverId, box: [...box] },
          }),
        onDone,
      );
    },
    autoCrop: (coverId) => {
      start('autocrop', () =>
        apiRequest('post', '/api/entries/{entry_id}/cover/recrop', {
          params,
          body: { cover_id: coverId, box: null },
        }),
      );
    },
    reject: (coverId) => {
      runWrite(() =>
        apiRequest('post', '/api/entries/{entry_id}/cover/reject', {
          params,
          body: { cover_id: coverId },
        }),
      );
    },
    showTitleTile: () => {
      runWrite(() => apiRequest('post', '/api/entries/{entry_id}/cover/clear', { params }));
    },
    accept: (coverId) => {
      runWrite(() =>
        apiRequest('post', '/api/entries/{entry_id}/cover/accept', {
          params,
          body: { cover_id: coverId },
        }),
      );
    },
    busy: job.running || write.isPending,
    progress: job.running ? `Working… ${String(percent)} %` : null,
    notice: job.result ? jobNotice(kind, job.result) : null,
    error: job.error ?? write.error,
    clear: () => {
      job.reset();
      write.reset();
    },
  };
}
