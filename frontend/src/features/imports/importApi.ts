// Runs an import job from the Import page; when it ends, the library, the IMPORT REVIEW queue and
// open entries refetch.
import { useQueryClient } from '@tanstack/react-query';

import { apiRequest, type JobStarted } from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import { REVIEW_KEY } from '../import-review/index.ts';
import { LIBRARY_DATA_KEYS, refreshLibraryData } from '../../shared/api/queryKeys.ts';
import type { CsvScale, SavedSite } from './importSetup.ts';

export type ImportRequest =
  | {
      readonly kind: 'spreadsheet';
      readonly path: string;
      readonly dryRun: boolean;
      readonly covers: boolean;
    }
  | { readonly kind: 'shopping'; readonly path: string; readonly dryRun: boolean }
  | { readonly kind: 'steam'; readonly dryRun: boolean }
  | {
      readonly kind: 'saved-pages';
      readonly site: SavedSite;
      readonly path: string;
      readonly dryRun: boolean;
    }
  | {
      readonly kind: 'csv';
      readonly path: string;
      readonly fileId: string;
      readonly scale: CsvScale;
      readonly dryRun: boolean;
    };

export function startImport(request: ImportRequest): Promise<JobStarted> {
  switch (request.kind) {
    case 'spreadsheet':
      return apiRequest('post', '/api/imports/spreadsheet', {
        body: { path: request.path, dry_run: request.dryRun, covers: request.covers },
      });
    case 'shopping':
      return apiRequest('post', '/api/imports/shopping', {
        body: { path: request.path, dry_run: request.dryRun },
      });
    case 'steam':
      return apiRequest('post', '/api/imports/steam', { body: { dry_run: request.dryRun } });
    case 'saved-pages':
      return apiRequest('post', '/api/imports/saved-pages', {
        body: { site: request.site, path: request.path, dry_run: request.dryRun },
      });
    case 'csv':
      return apiRequest('post', '/api/imports/csv', {
        body: {
          path: request.path,
          file_id: request.fileId,
          scale: request.scale,
          dry_run: request.dryRun,
        },
      });
  }
}

export function useImportRun() {
  const client = useQueryClient();
  const task = useJobTask(() => refreshLibraryData(client, [...LIBRARY_DATA_KEYS, REVIEW_KEY]));
  return {
    ...task,
    start: (request: ImportRequest) => {
      task.run(() => startImport(request));
    },
  };
}
