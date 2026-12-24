// FRIENDS (stages 41-42): list, import (a job), remove, a friend's library, the comparison and
// "add to my backlog". Every write invalidates through shared/api/queryKeys.ts.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiRequest } from '../../shared/api/client.ts';
import type { Medium } from '../../shared/api/client.ts';
import { FRIENDS_KEY, refreshLibraryData } from '../../shared/api/queryKeys.ts';

export const FRIENDS_LIST_KEY = [FRIENDS_KEY, 'list'] as const;

export function useFriends() {
  return useQuery({
    queryKey: FRIENDS_LIST_KEY,
    queryFn: ({ signal }) => apiRequest('get', '/api/friends', { signal }),
  });
}

export function startFriendImport(path: string, name: string | null) {
  return apiRequest('post', '/api/friends/import', { body: { path, name } });
}

export function useRemoveFriend() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (friendId: string) =>
      apiRequest('delete', '/api/friends/{friend_id}', { params: { friend_id: friendId } }),
    onSuccess: () => client.invalidateQueries({ queryKey: [FRIENDS_KEY] }),
  });
}

export function useFriendLibrary(friendId: string, medium: Medium) {
  return useQuery({
    queryKey: [FRIENDS_KEY, 'library', friendId, medium],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/friends/{friend_id}/library', {
        params: { friend_id: friendId },
        query: { medium },
        signal,
      }),
  });
}

export function useComparison(friendId: string, medium: Medium) {
  return useQuery({
    queryKey: [FRIENDS_KEY, 'compare', friendId, medium],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/friends/{friend_id}/compare', {
        params: { friend_id: friendId },
        query: { medium },
        signal,
      }),
  });
}

/** Adds a friend's WORK to my Backlog (QUICK-ADD path); my library data refreshes. */
export function useAddToBacklog(friendId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ workId, priority }: { workId: string; priority: number | null }) =>
      apiRequest('post', '/api/friends/{friend_id}/works/{work_id}/add-to-backlog', {
        params: { friend_id: friendId, work_id: workId },
        body: { priority },
      }),
    onSuccess: () => refreshLibraryData(client),
  });
}
