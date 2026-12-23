import { describe, expect, it } from 'vitest';

import { SHOPPING } from './__fixtures__/shopping.ts';
import { formatAmount, offersAt, onTheList, parseAmount, remainingTone } from './shopping.ts';

describe('shopping helpers (stage 32)', () => {
  it('formats and parses minor units', () => {
    expect(formatAmount(80000)).toBe('800');
    expect(formatAmount(1250)).toBe('12.50');
    expect(formatAmount(-11500)).toBe('-115');
    expect(formatAmount(5)).toBe('0.05');
    expect(parseAmount('800')).toBe(80000);
    expect(parseAmount(' 12,5 ')).toBe(1250);
    expect(parseAmount('1 200.05')).toBe(120005);
    expect(parseAmount('')).toBeNull();
    expect(parseAmount('-5')).toBeNull();
    expect(parseAmount('1.234')).toBeNull();
    expect(parseAmount('abc')).toBeNull();
  });

  it('reads the budget state and what is on the list', () => {
    const [cex, net] = SHOPPING.shops;
    expect(cex && remainingTone(cex)).toBe('ok');
    expect(net && remainingTone(net)).toBe('over');
    expect(remainingTone({ id: 'x', name: 'X', budget: null, spent: 0, remaining: null })).toBe(
      'none',
    );
    const okami = SHOPPING.items[0];
    expect(okami && offersAt(okami, 's-cex').map((o) => o.price)).toEqual([30000, 20000]);
    const listed = onTheList(SHOPPING);
    expect([...listed.lines]).toEqual(['w-1']);
    expect([...listed.platforms]).toEqual(['pl-ps2fat']);
    expect(onTheList(undefined).lines.size).toBe(0);
  });
});
