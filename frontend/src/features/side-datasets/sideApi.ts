// TanStack Query hooks for SIDE DATASETS (README §10). Every query of a dataset sits under
// [SIDE_KEY, datasetId], so one invalidation after an edit recomputes the panel at once.
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  apiRequest,
  type SideDataset,
  type SideItem,
  type SideSubject,
} from '../../shared/api/client.ts';

export const SIDE_KEY = 'side-datasets';

export function datasetKey(datasetId: string): readonly unknown[] {
  return [SIDE_KEY, datasetId];
}

export function itemsKey(datasetId: string, subjectId: string | null): readonly unknown[] {
  return [SIDE_KEY, datasetId, 'items', subjectId];
}

export function useSideDatasets() {
  return useQuery({
    queryKey: [SIDE_KEY, 'list'],
    queryFn: ({ signal }) => apiRequest('get', '/api/side-datasets', { signal }),
  });
}

function fetchDataset(datasetId: string, signal: AbortSignal) {
  return apiRequest('get', '/api/side-datasets/{dataset_id}', {
    params: { dataset_id: datasetId },
    signal,
  });
}

export function useSideDataset(datasetId: string) {
  return useQuery({
    queryKey: [...datasetKey(datasetId), 'detail'],
    queryFn: ({ signal }) => fetchDataset(datasetId, signal),
  });
}

export function useSideStats(datasetId: string) {
  return useQuery({
    queryKey: [...datasetKey(datasetId), 'stats'],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/side-datasets/{dataset_id}/stats', {
        params: { dataset_id: datasetId },
        signal,
      }),
  });
}

export function useSideExplorer(datasetId: string, subjectId: string | null, perspective: string) {
  return useQuery({
    queryKey: [...datasetKey(datasetId), 'explorer', subjectId, perspective],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/side-datasets/{dataset_id}/explorer', {
        params: { dataset_id: datasetId },
        query: { subject: subjectId ?? '', perspective },
        signal,
      }),
    enabled: subjectId !== null,
  });
}

export function fetchItems(datasetId: string, subjectId: string, signal?: AbortSignal) {
  return apiRequest('get', '/api/side-datasets/{dataset_id}/items', {
    params: { dataset_id: datasetId },
    query: { subject: subjectId },
    signal,
  });
}

export function useSideItems(datasetId: string, subjectId: string | null) {
  return useQuery({
    queryKey: itemsKey(datasetId, subjectId),
    queryFn: ({ signal }) => fetchItems(datasetId, subjectId ?? '', signal),
    enabled: subjectId !== null,
  });
}

/** Run an edit, then refetch everything of the dataset (stats included) and the list. */
export function useSideEdit(datasetId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (task: () => Promise<unknown>) => task(),
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: [...datasetKey(datasetId)] }),
        client.invalidateQueries({ queryKey: [SIDE_KEY, 'list'] }),
      ]),
  });
}

/** Send a new PLAY ORDER: the cache shows it at once, then the server's answer replaces it. */
export function useReorder(datasetId: string, subjectId: string) {
  const client = useQueryClient();
  const key = itemsKey(datasetId, subjectId);
  return useMutation({
    mutationFn: (items: readonly SideItem[]) =>
      apiRequest('put', '/api/side-datasets/{dataset_id}/subjects/{subject_id}/order', {
        params: { dataset_id: datasetId, subject_id: subjectId },
        body: { item_ids: items.map((item) => item.id) },
      }),
    onMutate: (items) => {
      client.setQueryData(key, items);
    },
    onSuccess: (items) => {
      client.setQueryData(key, items);
    },
    onSettled: () => client.invalidateQueries({ queryKey: [...datasetKey(datasetId)] }),
  });
}

/** Every dataset's details, for finding the SUBJECTS linked to an ENTRY (there are few datasets). */
export function useAllDatasetDetails() {
  const list = useSideDatasets();
  const details = useQueries({
    queries: (list.data ?? []).map((summary) => ({
      queryKey: [...datasetKey(summary.id), 'detail'],
      queryFn: ({ signal }: { signal: AbortSignal }) => fetchDataset(summary.id, signal),
    })),
  });
  return details.flatMap((query) => (query.data ? [query.data] : []));
}

export interface LinkedSubject {
  readonly dataset: SideDataset;
  readonly subject: SideSubject;
}

/** The SUBJECTS (of any SIDE DATASET) linked to this ENTRY. */
export function useLinkedSubjects(entryId: string): LinkedSubject[] {
  return useAllDatasetDetails().flatMap((dataset) =>
    dataset.subjects
      .filter((subject) => subject.entry_id === entryId)
      .map((subject) => ({ dataset, subject })),
  );
}
