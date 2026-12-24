import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useMemo, useState } from 'react';
import { Link } from 'react-router';

import { ApiError } from '../../shared/api/client.ts';
import { refreshLibraryData } from '../../shared/api/queryKeys.ts';
import { PartyPlay } from './play/PartyPlay.tsx';
import type { OwnerPartyState, PartyState } from './play/types.ts';
import { usePartyPolling } from './play/usePartyPolling.ts';
import {
  endParty,
  finishParty,
  loadParty,
  ownerActions,
  qrUrl,
  releaseSeat,
  restartParty,
  type PartyFinish,
} from './pickPartyApi.ts';
import { usePickParty } from './pickPartySession.ts';
import { SetupView } from './SetupView.tsx';
import { draftFromParty, toSetupIn, type SetupDraft } from './setupDraft.ts';

function message(failure: unknown): string {
  return failure instanceof Error ? failure.message : String(failure);
}

function Invite({ state, onState }: { state: OwnerPartyState; onState: (s: PartyState) => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <aside className="pp-invite" aria-label="Invite">
      <img src={qrUrl(state.party_id)} alt="QR code of the guest link" width={180} height={180} />
      <div>
        <p className="pp-guest-url">
          <code>{state.guest_url}</code>{' '}
          <button
            type="button"
            onClick={() => {
              void navigator.clipboard?.writeText(state.guest_url).then(() => setCopied(true));
            }}
          >
            {copied ? 'Copied' : 'Copy'}
          </button>
        </p>
        <p className="muted">
          The party ends {Math.max(1, Math.ceil(state.seconds_left / 60))} min from now (15 min
          after it started).
        </p>
        <p className="muted">
          {state.guest_joined
            ? 'Your guest has joined.'
            : 'Waiting for your guest to open the link…'}
        </p>
        {state.guest_joined && (
          <button
            type="button"
            onClick={() => {
              void releaseSeat(state.party_id).then(onState);
            }}
          >
            Release guest seat
          </button>
        )}
      </div>
    </aside>
  );
}

function Finished({ result, onDone }: { result: PartyFinish; onDone: () => void }) {
  return (
    <section className="pp-finished" aria-label="Party finished">
      <h2>Party finished</h2>
      {result.added.length > 0 ? (
        <>
          <p>Added to your backlog (metadata and covers arrive in the background):</p>
          <ul>
            {result.added.map((item) => (
              <li key={item.item_id}>
                <Link to={`/entries/${item.entry_id}`}>{item.title}</Link>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="muted">Nothing was added to your backlog.</p>
      )}
      {result.skipped.length > 0 && (
        <ul>
          {result.skipped.map((item) => (
            <li key={item.item_id}>
              {item.title}: not added ({item.reason})
              {item.entry_id && (
                <>
                  {' '}
                  <Link to={`/entries/${item.entry_id}`}>open</Link>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      <button type="button" onClick={onDone}>
        New party
      </button>
    </section>
  );
}

/** A running party on the owner's side: the invite, the round, and the owner's controls. */
export function OwnerParty({ partyId }: { partyId: string }) {
  const { setPartyId } = usePickParty();
  const queryClient = useQueryClient();
  const load = useCallback(() => loadParty(partyId), [partyId]);
  const [active, setActive] = useState(true);
  const polled = usePartyPolling<OwnerPartyState>(load, active);
  const actions = useMemo(() => ownerActions(partyId), [partyId]);
  const [newSet, setNewSet] = useState<SetupDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [finished, setFinished] = useState<PartyFinish | null>(null);

  const state = polled.state;
  const running = state === null || state.phase === 'swipe' || state.phase === 'tiers';
  if (running !== active) setActive(running);
  const onState = (next: PartyState) => polled.setState({ ...state, ...next } as OwnerPartyState);

  if (finished) {
    return <Finished result={finished} onDone={() => setPartyId(null)} />;
  }
  if (polled.error instanceof ApiError && polled.error.status === 404) {
    return (
      <section>
        <p>This party has ended (it expired, or the server restarted).</p>
        <button type="button" onClick={() => setPartyId(null)}>
          New party
        </button>
      </section>
    );
  }
  if (!state) {
    return <p className="muted">Loading the party…</p>;
  }

  const run = (task: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    task().then(
      () => setBusy(false),
      (failure: unknown) => {
        setError(message(failure));
        setBusy(false);
      },
    );
  };
  const finish = () => {
    const adds = state.new_works.filter((w) => w.choice === 'add_to_backlog').length;
    const text =
      `Finish the party? It ends for your guest too` +
      (adds ? ` and adds ${String(adds)} work(s) to your backlog.` : '.');
    if (!window.confirm(text)) return;
    run(async () => {
      const result = await finishParty(partyId);
      await refreshLibraryData(queryClient);
      setFinished(result);
    });
  };
  const end = () => {
    if (!window.confirm('End the party? Nothing is added, and the guest link stops working.')) {
      return;
    }
    run(async () => {
      await endParty(partyId);
      setPartyId(null);
    });
  };

  if (newSet) {
    return (
      <SetupView
        medium={state.medium}
        onMedium={null}
        draft={newSet}
        onDraft={setNewSet}
        startLabel="Start the new set"
        busy={busy}
        error={error}
        onStart={() => {
          run(async () => {
            polled.setState(await restartParty(partyId, toSetupIn(newSet)));
            setNewSet(null);
          });
        }}
      />
    );
  }

  return (
    <div className="pp-owner">
      <Invite state={state} onState={onState} />
      <div className="pp-play">
        <PartyPlay
          state={state}
          actions={actions}
          onState={onState}
          noMatch={
            <div className="pp-buttons-row">
              <button type="button" onClick={() => setNewSet(draftFromParty(state))}>
                New set
              </button>
              <button type="button" disabled={busy} onClick={finish}>
                Close the party
              </button>
            </div>
          }
          afterResult={
            <button type="button" className="primary" disabled={busy} onClick={finish}>
              Finish party
            </button>
          }
        />
      </div>
      <div className="pp-controls">
        <button type="button" className="danger" disabled={busy} onClick={end}>
          End party
        </button>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
