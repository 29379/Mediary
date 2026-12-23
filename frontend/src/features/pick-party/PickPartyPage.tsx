import { useState } from 'react';

import { ENABLED_MEDIA } from '../library/index.ts';
import { useCurrentMedium } from '../../shared/ui/currentMedium.ts';
import { OwnerParty } from './OwnerParty.tsx';
import { createParty } from './pickPartyApi.ts';
import { usePickParty } from './pickPartySession.ts';
import { SetupView } from './SetupView.tsx';
import { EMPTY_SETUP, toSetupIn } from './setupDraft.ts';
import './pick-party.css';
import './play/play.css';

/** PICK PARTY (README §11): set a party up, invite a friend by QR code, swipe, tier, and see
 * the JOINT TIER LIST. The party stays while you move around the app, not across a reload. */
export function PickPartyPage() {
  const { partyId, setPartyId, draft, setDraft } = usePickParty();
  const [medium, setMedium] = useCurrentMedium(ENABLED_MEDIA);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  return (
    <div className="pick-party-page">
      <h1>Pick party</h1>
      {partyId ? (
        <OwnerParty partyId={partyId} />
      ) : (
        <>
          <p className="muted">
            Decide with a friend what to play, read, watch or listen to next: tick candidates,
            start, and let your friend scan the QR code (any browser, no app needed).
          </p>
          <SetupView
            medium={medium}
            onMedium={setMedium}
            draft={draft}
            onDraft={setDraft}
            startLabel="Start"
            busy={busy}
            error={error}
            onStart={() => {
              setBusy(true);
              setError(null);
              createParty(medium, toSetupIn(draft)).then(
                (state) => {
                  setBusy(false);
                  setDraft(EMPTY_SETUP);
                  setPartyId(state.party_id);
                },
                (failure: unknown) => {
                  setBusy(false);
                  setError(failure instanceof Error ? failure.message : String(failure));
                },
              );
            }}
          />
        </>
      )}
    </div>
  );
}
