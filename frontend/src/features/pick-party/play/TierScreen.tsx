import { useState, type DragEvent } from 'react';

import { tierProgress } from './format.ts';
import { allPlaced, inTier, place, unplaced, type Placements } from './tierPlacement.ts';
import {
  TIER_COLOURS,
  TIERS,
  type PartyActions,
  type PartyCard,
  type PartyState,
  type Tier,
} from './types.ts';

const DRAG_TYPE = 'text/x-pick-party-card';

function Tile({
  card,
  current,
  onPlace,
}: {
  card: PartyCard;
  current: Tier | undefined;
  onPlace: (tier: Tier | null) => void;
}) {
  return (
    <li
      className="pp-tile"
      draggable
      onDragStart={(event) => {
        event.dataTransfer.setData(DRAG_TYPE, card.id);
        event.dataTransfer.effectAllowed = 'move';
      }}
    >
      <img src={card.image_url} alt="" draggable={false} />
      <span className="pp-tile-title">{card.title}</span>
      <span className="pp-tier-buttons" role="group" aria-label={`Tier for ${card.title}`}>
        {TIERS.map((tier) => (
          <button
            key={tier}
            type="button"
            aria-pressed={current === tier}
            style={{ background: current === tier ? TIER_COLOURS[tier] : undefined }}
            onClick={() => onPlace(current === tier ? null : tier)}
          >
            {tier}
          </button>
        ))}
      </span>
    </li>
  );
}

/** TIERS: every survivor into S–D, by drag (desktop) or by its tier buttons (phone). */
export function TierScreen({
  state,
  actions,
  onState,
}: {
  state: PartyState;
  actions: PartyActions;
  onState: (state: PartyState) => void;
}) {
  const [placements, setPlacements] = useState<Placements>(state.my_tiers);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cards = new Map(state.cards.map((card) => [card.id, card]));

  const save = (next: Placements, done: boolean) => {
    setError(null);
    if (done) setBusy(true);
    actions.placeTiers(next, done).then(
      (answer) => {
        if (done) onState(answer);
        setBusy(false);
      },
      (failure: unknown) => {
        setError(failure instanceof Error ? failure.message : String(failure));
        setBusy(false);
      },
    );
  };
  const placeItem = (itemId: string, tier: Tier | null) => {
    const next = place(placements, itemId, tier);
    setPlacements(next);
    save(next, false); // the other side sees "n / total placed"
  };
  const onDrop = (tier: Tier | null) => (event: DragEvent<HTMLElement>) => {
    event.preventDefault();
    const itemId = event.dataTransfer.getData(DRAG_TYPE);
    if (itemId && cards.has(itemId)) placeItem(itemId, tier);
  };
  const allowDrop = (event: DragEvent<HTMLElement>) => {
    event.preventDefault();
  };
  const tile = (id: string) => {
    const card = cards.get(id);
    return (
      card && (
        <Tile
          key={id}
          card={card}
          current={placements[id]}
          onPlace={(tier) => placeItem(id, tier)}
        />
      )
    );
  };

  if (state.me.tiers_done) {
    return (
      <p className="pp-waiting">
        Your tiers are done. Waiting for the other side ({tierProgress(state.other)}).
      </p>
    );
  }
  const waiting = unplaced(state.survivors, placements);
  return (
    <section className="pp-tiers" aria-label="Tiers">
      <p className="pp-progress">
        You: {tierProgress({ ...state.me, tiers_placed: state.survivors.length - waiting.length })}{' '}
        · Other side: {tierProgress(state.other)}
      </p>
      <div className="pp-board">
        {TIERS.map((tier) => (
          <div key={tier} className="pp-row" onDragOver={allowDrop} onDrop={onDrop(tier)}>
            <span className="pp-row-label" style={{ background: TIER_COLOURS[tier] }}>
              {tier}
            </span>
            <ul className="pp-row-tiles" aria-label={`Tier ${tier}`}>
              {inTier(state.survivors, placements, tier).map(tile)}
            </ul>
          </div>
        ))}
      </div>
      {waiting.length > 0 && (
        <div className="pp-tray" onDragOver={allowDrop} onDrop={onDrop(null)}>
          <h3>To place ({waiting.length})</h3>
          <ul className="pp-row-tiles" aria-label="To place">
            {waiting.map(tile)}
          </ul>
        </div>
      )}
      <button
        type="button"
        className="pp-done"
        disabled={busy || !allPlaced(state.survivors, placements)}
        onClick={() => save(placements, true)}
      >
        Done
      </button>
      {error && (
        <p role="alert" className="pp-error">
          {error}
        </p>
      )}
    </section>
  );
}
