// The TIERS phase of PICK PARTY, on owner and guest pages alike. Drag uses @dnd-kit/core with the
// Tier lists' sensors (beta round, global observation 1): mouse after 5 px, touch after a 200 ms
// press (so a swipe still scrolls), keyboard from the grip; the S–D buttons stay for taps.
import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  MouseSensor,
  TouchSensor,
  pointerWithin,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from '@dnd-kit/core';
import { useState, type ReactNode } from 'react';

import { tierProgress } from './format.ts';
import {
  allPlaced,
  dropTier,
  inTier,
  place,
  tierDropId,
  TRAY_DROP,
  unplaced,
  type Placements,
} from './tierPlacement.ts';
import {
  TIER_COLOURS,
  TIERS,
  type PartyActions,
  type PartyCard,
  type PartyState,
  type Tier,
} from './types.ts';

function DropZone({
  id,
  className,
  children,
}: {
  id: string;
  className: string;
  children: ReactNode;
}) {
  const { setNodeRef, isOver } = useDroppable({ id });
  return (
    <div ref={setNodeRef} className={`${className}${isOver ? ' pp-drop-over' : ''}`}>
      {children}
    </div>
  );
}

function Tile({
  card,
  current,
  onPlace,
}: {
  card: PartyCard;
  current: Tier | undefined;
  onPlace: (tier: Tier | null) => void;
}) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: card.id });
  return (
    <li ref={setNodeRef} className="pp-tile" style={{ opacity: isDragging ? 0.35 : undefined }}>
      <button
        type="button"
        className="pp-tile-grip"
        aria-label={`Drag ${card.title}`}
        {...attributes}
        {...listeners}
      >
        <img src={card.image_url} alt="" draggable={false} />
        <span className="pp-tile-title">{card.title}</span>
      </button>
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
  const [dragged, setDragged] = useState<string | null>(null);
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 200, tolerance: 8 } }),
    useSensor(KeyboardSensor),
  );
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
  const onDragStart = (event: DragStartEvent) => {
    setDragged(String(event.active.id));
  };
  const onDragEnd = (event: DragEndEvent) => {
    setDragged(null);
    const itemId = String(event.active.id);
    const tier = dropTier(event.over ? String(event.over.id) : null);
    if (tier !== undefined && cards.has(itemId) && (placements[itemId] ?? null) !== tier) {
      placeItem(itemId, tier);
    }
  };
  const draggedCard = dragged === null ? undefined : cards.get(dragged);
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
      <DndContext
        sensors={sensors}
        collisionDetection={pointerWithin}
        onDragStart={onDragStart}
        onDragEnd={onDragEnd}
        onDragCancel={() => {
          setDragged(null);
        }}
      >
        <div className="pp-board">
          {TIERS.map((tier) => (
            <DropZone key={tier} id={tierDropId(tier)} className="pp-row">
              <span className="pp-row-label" style={{ background: TIER_COLOURS[tier] }}>
                {tier}
              </span>
              <ul className="pp-row-tiles" aria-label={`Tier ${tier}`}>
                {inTier(state.survivors, placements, tier).map(tile)}
              </ul>
            </DropZone>
          ))}
        </div>
        {waiting.length > 0 && (
          <DropZone id={TRAY_DROP} className="pp-tray">
            <h3>To place ({waiting.length})</h3>
            <ul className="pp-row-tiles" aria-label="To place">
              {waiting.map(tile)}
            </ul>
          </DropZone>
        )}
        <DragOverlay>
          {draggedCard && (
            <span className="pp-tile pp-tile-overlay">
              <img src={draggedCard.image_url} alt="" draggable={false} />
              <span className="pp-tile-title">{draggedCard.title}</span>
            </span>
          )}
        </DragOverlay>
      </DndContext>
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
