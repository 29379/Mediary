import { PartyPlay } from '../features/pick-party/play/PartyPlay.tsx';
import { usePartyPolling } from '../features/pick-party/play/usePartyPolling.ts';
import { GuestError, guestActions, loadState } from './guestApi.ts';

const MEDIUM_VERB: Readonly<Record<string, string>> = {
  game: 'play',
  book: 'read',
  film: 'watch',
  tv: 'watch',
  album: 'listen to',
};

/** The guest's page: the same round screens as the owner's, over the guest listener. */
export function GuestApp() {
  // The guest keeps polling in every phase: the owner may start a new set or end the party.
  const { state, error, setState } = usePartyPolling(loadState, true);

  if (error instanceof GuestError && error.status === 404) {
    return <p className="pp-waiting">This party has ended. Thanks for playing!</p>;
  }
  if (error instanceof GuestError && error.status === 403) {
    return (
      <p className="pp-waiting">
        This party is full: someone else has joined it. Ask your host to release the seat.
      </p>
    );
  }
  if (!state) {
    return <p className="pp-muted">{error ? 'Connecting…' : 'Joining the party…'}</p>;
  }
  return (
    <>
      <h1 className="pp-heading">
        Pick party: what to {MEDIUM_VERB[state.medium] ?? 'choose'} next
      </h1>
      <PartyPlay
        state={state}
        actions={guestActions}
        onState={setState}
        noMatch={<p className="pp-muted">Your host can start a new set.</p>}
      />
    </>
  );
}
