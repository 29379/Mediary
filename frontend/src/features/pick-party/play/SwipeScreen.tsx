import { useEffect, useRef, useState, type PointerEvent } from 'react';

import { CardView } from './CardView.tsx';
import { swipeProgress } from './format.ts';
import { dragTransform, keyVote, nextCard, swipeDecision } from './gesture.ts';
import type { PartyActions, PartyState, Vote } from './types.ts';

interface Drag {
  readonly x: number;
  readonly y: number;
  readonly t: number;
  readonly pointer: number;
}

/** SWIPE: one card at a time; drag right / left, the buttons, or ← / → on a keyboard. */
export function SwipeScreen({
  state,
  actions,
  onState,
}: {
  state: PartyState;
  actions: PartyActions;
  onState: (state: PartyState) => void;
}) {
  const card = nextCard(state.cards, state.my_votes);
  const [history, setHistory] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dx, setDx] = useState(0);
  const drag = useRef<Drag | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);

  const send = (itemId: string, vote: Vote | null) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    actions.vote(itemId, vote).then(
      (next) => {
        setHistory((old) => (vote === null ? old.slice(0, -1) : [...old, itemId]));
        onState(next);
        setBusy(false);
      },
      (failure: unknown) => {
        setError(failure instanceof Error ? failure.message : String(failure));
        setBusy(false);
      },
    );
  };
  const decide = (vote: Vote) => {
    if (card) send(card.id, vote);
  };
  const decideRef = useRef(decide);
  useEffect(() => {
    decideRef.current = decide;
  });

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;
      const vote = keyVote(event.key);
      if (vote) {
        event.preventDefault();
        decideRef.current(vote);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
    };
  }, []);

  const lastVoted = history.at(-1);
  const onDown = (event: PointerEvent<HTMLDivElement>) => {
    drag.current = {
      x: event.clientX,
      y: event.clientY,
      t: event.timeStamp,
      pointer: event.pointerId,
    };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };
  const onMove = (event: PointerEvent<HTMLDivElement>) => {
    if (drag.current?.pointer === event.pointerId) setDx(event.clientX - drag.current.x);
  };
  const onUp = (event: PointerEvent<HTMLDivElement>) => {
    const start = drag.current;
    drag.current = null;
    setDx(0);
    if (!start || start.pointer !== event.pointerId) return;
    const width = cardRef.current?.getBoundingClientRect().width || 320;
    const vote = swipeDecision(
      { dx: event.clientX - start.x, dy: event.clientY - start.y, ms: event.timeStamp - start.t },
      width,
    );
    if (vote) decide(vote);
  };

  return (
    <section className="pp-swipe" aria-label="Swipe">
      <p className="pp-progress">
        You: {swipeProgress(state.me)} · Other side: {swipeProgress(state.other)}
      </p>
      {card ? (
        <>
          <div
            ref={cardRef}
            className={`pp-card${dx > 0 ? ' pp-leaning-yes' : dx < 0 ? ' pp-leaning-no' : ''}`}
            style={{ transform: dx ? dragTransform(dx, 320) : undefined }}
            onPointerDown={onDown}
            onPointerMove={onMove}
            onPointerUp={onUp}
            onPointerCancel={() => {
              drag.current = null;
              setDx(0);
            }}
            aria-label={card.title}
            role="group"
          >
            <CardView card={card} />
          </div>
          <div className="pp-buttons">
            <button type="button" className="pp-no" disabled={busy} onClick={() => decide('no')}>
              ← No
            </button>
            <button type="button" className="pp-yes" disabled={busy} onClick={() => decide('yes')}>
              Yes →
            </button>
          </div>
        </>
      ) : (
        <p className="pp-waiting">
          All swiped. Waiting for the other side ({swipeProgress(state.other)}).
        </p>
      )}
      {lastVoted && (
        <button
          type="button"
          className="pp-undo"
          disabled={busy}
          onClick={() => send(lastVoted, null)}
        >
          Undo last
        </button>
      )}
      {error && (
        <p role="alert" className="pp-error">
          {error}
        </p>
      )}
    </section>
  );
}
