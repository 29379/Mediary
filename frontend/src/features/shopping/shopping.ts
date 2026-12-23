// Pure helpers for the SHOPPING LIST (stage 32). Amounts are integer minor units (grosze /
// cents) of one unnamed currency: 80000 is shown as "800", 1250 as "12.50".
import type {
  PriceOfferOut,
  ShopOut,
  ShoppingItemOut,
  ShoppingOut,
} from '../../shared/api/client.ts';

/** 80000 → "800", 1250 → "12.50", -11500 → "-115". */
export function formatAmount(minor: number): string {
  const sign = minor < 0 ? '-' : '';
  const abs = Math.abs(minor);
  const whole = Math.floor(abs / 100);
  const cents = abs % 100;
  return cents === 0
    ? `${sign}${String(whole)}`
    : `${sign}${String(whole)}.${String(cents).padStart(2, '0')}`;
}

const AMOUNT = /^(\d+)(?:[.,](\d{1,2}))?$/;

/** "12", "12.5", "12,50", " 1 200 " → minor units; null when empty, negative or not a number. */
export function parseAmount(text: string): number | null {
  const match = AMOUNT.exec(text.replace(/\s/g, ''));
  if (!match) {
    return null;
  }
  const whole = Number(match[1]);
  const cents = Number((match[2] ?? '0').padEnd(2, '0'));
  return whole * 100 + cents;
}

/** How a SHOP's remaining budget reads: none (no budget), over (below zero) or ok. */
export function remainingTone(shop: ShopOut): 'none' | 'over' | 'ok' {
  if (shop.remaining === null) {
    return 'none';
  }
  return shop.remaining < 0 ? 'over' : 'ok';
}

/** An item's offers at one SHOP, cheapest first (the server sends them by shop, then price). */
export function offersAt(item: ShoppingItemOut, shopId: string): readonly PriceOfferOut[] {
  return item.offers.filter((offer) => offer.shop_id === shopId);
}

/** Which want lines and hardware PLATFORMS already have an item (one item each). */
export function onTheList(shopping: ShoppingOut | undefined): {
  readonly lines: ReadonlySet<string>;
  readonly platforms: ReadonlySet<string>;
} {
  const items = shopping?.items ?? [];
  return {
    lines: new Set(items.flatMap((item) => (item.want_line_id ? [item.want_line_id] : []))),
    platforms: new Set(items.flatMap((item) => (item.platform_id ? [item.platform_id] : []))),
  };
}
