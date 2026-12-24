import { useState } from 'react';

import { ENABLED_MEDIA, mediumLabel } from '../library/index.ts';
import { useCurrentMedium } from '../../shared/ui/currentMedium.ts';
import { OwnerParty } from './OwnerParty.tsx';
import { createParty, useLiveParties, type LiveParty } from './pickPartyApi.ts';
import { usePickParty } from './pickPartySession.ts';
import { SetupView } from './SetupView.tsx';
import { EMPTY_SETUP, toSetupIn } from './setupDraft.ts';
import './pick-party.css';
import './play/play.css';

/** "Ends in 12 min" for a party's time left. */
function minutesLeft(seconds: number): string {
  return seconds < 60 ? 'ends in under a minute' : `ends in ${String(Math.ceil(seconds / 60))} min`;
}

/** Parties still running on the server, e.g. after a reload of this page (K.37). */
function LiveParties({
  parties,
  onResume,
}: {
  parties: readonly LiveParty[];
  onResume: (id: string) => void;
}) {
  if (parties.length === 0) {
    return null;
  }
  return (
    <section className="pp-live" aria-labelledby="pp-live">
      <h2 id="pp-live">Running parties</h2>
      <ul>
        {parties.map((party) => (
          <li key={party.party_id}>
            {mediumLabel(party.medium)} · round {party.round} · {party.phase.replace('_', ' ')} ·{' '}
            {minutesLeft(party.seconds_left)}{' '}
            <button
              type="button"
              onClick={() => {
                onResume(party.party_id);
              }}
            >
              Resume
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** PICK PARTY (README §11): set a party up, invite a friend by QR code, swipe, tier, and see
 * the JOINT TIER LIST. A party lives 15 minutes from its start; after a reload of this page a
 * running one can be resumed from the list. */
export function PickPartyPage() {
  const { partyId, setPartyId, draft, setDraft } = usePickParty();
  const [medium, setMedium] = useCurrentMedium(ENABLED_MEDIA);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const live = useLiveParties(partyId === null);

  return (
    <div className="pick-party-page">
      <h1>Pick party</h1>
      {partyId ? (
        <OwnerParty partyId={partyId} />
      ) : (
        <>
          <LiveParties parties={live.data ?? []} onResume={setPartyId} />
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
