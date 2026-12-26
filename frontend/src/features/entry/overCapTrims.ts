// Remove-only ❤️ trims a write left necessary (ADR-0027, stage 51): see `OverCapTrimsProvider`.
import { createContext, useContext } from 'react';

import type { Medium, OverCapPeriod } from '../../shared/api/client.ts';

/** Offers a trim for each PERIOD a write left over its ❤️ cap (none: nothing opens). */
export type OfferTrims = (medium: Medium, periods: readonly OverCapPeriod[] | undefined) => void;

// Without a provider (a page rendered alone in a test) nothing opens.
export const OverCapTrimsContext = createContext<OfferTrims>(() => undefined);

export function useOfferTrims(): OfferTrims {
  return useContext(OverCapTrimsContext);
}
