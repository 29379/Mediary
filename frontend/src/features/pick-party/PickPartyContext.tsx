// The owner's party lives in in-app memory (README §11): this provider sits above the routes,
// so the party survives moving around the app; a full reload loses it (the server forgets it
// later by TTL).
import { useMemo, useState, type ReactNode } from 'react';

import { PickPartyContext } from './pickPartySession.ts';
import { EMPTY_SETUP, type SetupDraft } from './setupDraft.ts';

export function PickPartyProvider({ children }: { children: ReactNode }) {
  const [partyId, setPartyId] = useState<string | null>(null);
  const [draft, setDraft] = useState<SetupDraft>(EMPTY_SETUP);
  const value = useMemo(() => ({ partyId, setPartyId, draft, setDraft }), [partyId, draft]);
  return <PickPartyContext value={value}>{children}</PickPartyContext>;
}
