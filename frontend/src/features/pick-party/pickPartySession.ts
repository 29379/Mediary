// The owner's party in in-app memory (README §11): see `PickPartyProvider`.
import { createContext, useContext } from 'react';

import type { SetupDraft } from './setupDraft.ts';

export interface PickPartySession {
  readonly partyId: string | null;
  readonly setPartyId: (partyId: string | null) => void;
  /** The setup being prepared (kept while moving around the app). */
  readonly draft: SetupDraft;
  readonly setDraft: (draft: SetupDraft) => void;
}

export const PickPartyContext = createContext<PickPartySession | null>(null);

export function usePickParty(): PickPartySession {
  const session = useContext(PickPartyContext);
  if (!session) throw new Error('usePickParty needs a PickPartyProvider');
  return session;
}
