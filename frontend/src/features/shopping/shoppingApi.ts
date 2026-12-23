// The SHOPPING LIST query and writes (stage 32). Every write answers the whole list, which goes
// straight into the cache; the PLATFORMS refetch too (hardware items count as a use).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiRequest, type ShoppingOut } from '../../shared/api/client.ts';
import { PLATFORMS_KEY, SHOPPING_KEY, refreshLibraryData } from '../../shared/api/queryKeys.ts';

export function useShopping() {
  return useQuery({
    queryKey: [SHOPPING_KEY],
    queryFn: ({ signal }) => apiRequest('get', '/api/shopping', { signal }),
  });
}

export function useShoppingWrite() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (task: () => Promise<ShoppingOut>) => task(),
    onSuccess: (listing) => {
      client.setQueryData([SHOPPING_KEY], listing);
    },
    onSettled: () => refreshLibraryData(client, [[SHOPPING_KEY], PLATFORMS_KEY]),
  });
}
