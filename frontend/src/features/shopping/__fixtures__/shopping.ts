import type { ShoppingItemOut, ShoppingOut } from '../../../shared/api/client.ts';

export function makeItem(
  overrides: Partial<ShoppingItemOut> & { id: string; label: string },
): ShoppingItemOut {
  return {
    name: overrides.label,
    want_line_id: null,
    platform_id: null,
    entry_id: null,
    medium: null,
    platform_name: null,
    offers: [],
    ...overrides,
  };
}

/** CEX: budget 800, offers of 300 (buy) and 200 (not buy) → 500 left; NET over budget. */
export const SHOPPING: ShoppingOut = {
  shops: [
    { id: 's-cex', name: 'CEX', budget: 80000, spent: 30000, remaining: 50000 },
    { id: 's-net', name: 'NET', budget: 40000, spent: 45000, remaining: -5000 },
  ],
  items: [
    makeItem({
      id: 'i-okami',
      label: 'Okami',
      want_line_id: 'w-1',
      entry_id: 'e-okami',
      medium: 'game',
      platform_name: 'PS2',
      offers: [
        { id: 'o-1', shop_id: 's-cex', price: 30000, buy: true },
        { id: 'o-2', shop_id: 's-cex', price: 20000, buy: false },
        { id: 'o-3', shop_id: 's-net', price: 45000, buy: true },
      ],
    }),
    makeItem({ id: 'i-ps2', label: 'PS2 FAT', platform_id: 'pl-ps2fat', platform_name: 'PS2 FAT' }),
  ],
};
