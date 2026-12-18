import {
  closestCenter,
  DndContext,
  DragOverlay,
  KeyboardSensor,
  MouseSensor,
  pointerWithin,
  TouchSensor,
  useDroppable,
  useSensor,
  useSensors,
  type CollisionDetection,
  type DragEndEvent,
  type DragStartEvent,
} from '@dnd-kit/core';
import {
  rectSortingStrategy,
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useMemo, useState, type CSSProperties } from 'react';

import { COVER_RATIO } from '../library/index.ts';
import {
  containerDropId,
  containerKeys,
  dropMove,
  layoutOf,
  RANKING_ROW,
  TRAY,
  type ContainerKey,
  type Drop,
} from './layout.ts';
import { labelInk } from './tiers.ts';
import type { Tier, TierList, TierTile } from './types.ts';

/** Tiles win over the container they sit in; off every target, the nearest one counts. */
const collision: CollisionDetection = (args) => {
  const within = pointerWithin(args);
  const tiles = within.filter((hit) => !String(hit.id).startsWith('container:'));
  if (tiles.length > 0) {
    return tiles;
  }
  return within.length > 0 ? within : closestCenter(args);
};

function TileView({ tile, ratio, rank }: { tile: TierTile; ratio: string; rank: number | null }) {
  const caption = tile.year === null ? tile.title : `${tile.title} (${String(tile.year)})`;
  return (
    <span className="tier-tile-face" style={{ aspectRatio: ratio }}>
      <img src={tile.tile_url} alt={caption} title={caption} draggable={false} loading="lazy" />
      {rank !== null && <span className="tier-rank">{rank}</span>}
    </span>
  );
}

function SortableTile({
  tile,
  ratio,
  rank,
  onRemove,
}: {
  tile: TierTile;
  ratio: string;
  rank: number | null;
  onRemove: (() => void) | null;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: tile.entry_id,
  });
  const style: CSSProperties = {
    transform: CSS.Translate.toString(transform),
    transition,
    opacity: isDragging ? 0.35 : undefined,
  };
  return (
    <li ref={setNodeRef} className="tier-tile" style={style} data-entry={tile.entry_id}>
      <button
        type="button"
        className="tier-tile-grip"
        aria-label={`Drag ${tile.title}`}
        {...attributes}
        {...listeners}
      >
        <TileView tile={tile} ratio={ratio} rank={rank} />
      </button>
      {onRemove && (
        <button
          type="button"
          className="tier-tile-remove"
          aria-label={`Back to the tray: ${tile.title}`}
          onClick={onRemove}
        >
          ×
        </button>
      )}
    </li>
  );
}

function TileRow({
  containerKey,
  ids,
  tiles,
  ratio,
  ranked,
  onRemove,
  label,
}: {
  containerKey: ContainerKey;
  ids: readonly string[];
  tiles: ReadonlyMap<string, TierTile>;
  ratio: string;
  ranked: boolean;
  onRemove: ((entryId: string) => void) | null;
  label: string;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: containerDropId(containerKey) });
  return (
    <SortableContext id={containerKey} items={[...ids]} strategy={rectSortingStrategy}>
      <ul
        ref={setNodeRef}
        className={`tier-tiles${isOver ? ' tier-tiles-over' : ''}`}
        aria-label={label}
      >
        {ids.map((id, index) => {
          const tile = tiles.get(id);
          return tile ? (
            <SortableTile
              key={id}
              tile={tile}
              ratio={ratio}
              rank={ranked ? index + 1 : null}
              onRemove={
                onRemove
                  ? () => {
                      onRemove(id);
                    }
                  : null
              }
            />
          ) : null;
        })}
        {ids.length === 0 && <li className="tier-empty muted">Drop here</li>}
      </ul>
    </SortableContext>
  );
}

function TierLabel({ tier }: { tier: Tier }) {
  return (
    <div className="tier-label" style={{ background: tier.colour, color: labelInk(tier.colour) }}>
      {tier.label}
    </div>
  );
}

/**
 * The tiers (or the RANKING row) and the candidate tray. Tiles are dragged with the mouse, a
 * long press on touch screens, or the keyboard (Space, arrows, Space); `onDrop` gets the move.
 */
export function TierBoard({
  list,
  tray,
  onDrop,
}: {
  list: TierList;
  tray: readonly TierTile[];
  onDrop: (drop: Drop) => void;
}) {
  const [activeId, setActiveId] = useState<string | null>(null);
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 200, tolerance: 8 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const layout = useMemo(() => layoutOf(list, tray), [list, tray]);
  const tiles = useMemo(() => {
    const map = new Map<string, TierTile>();
    for (const tile of [...tray, ...list.placements]) {
      map.set(tile.entry_id, tile);
    }
    return map;
  }, [list, tray]);
  const tiers = new Map(list.tiers.map((tier) => [tier.id, tier]));
  const ratio = COVER_RATIO[list.medium];
  const active = activeId === null ? null : (tiles.get(activeId) ?? null);

  const onDragStart = (event: DragStartEvent) => {
    setActiveId(String(event.active.id));
  };
  const onDragEnd = (event: DragEndEvent) => {
    setActiveId(null);
    const drop = dropMove(
      layout,
      String(event.active.id),
      event.over ? String(event.over.id) : null,
    );
    if (drop) {
      onDrop(drop);
    }
  };
  const remove = (entryId: string) => {
    onDrop({ entryId, target: TRAY, index: 0 });
  };

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={collision}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onDragCancel={() => {
        setActiveId(null);
      }}
    >
      <div className="tier-board">
        {containerKeys(list)
          .filter((key) => key !== TRAY)
          .map((key) => {
            const tier = tiers.get(key);
            const label = key === RANKING_ROW ? 'Ranking' : `Tier ${tier?.label ?? ''}`;
            return (
              <section key={key} className="tier-row-band" aria-label={label}>
                {tier && <TierLabel tier={tier} />}
                <TileRow
                  containerKey={key}
                  ids={layout[key] ?? []}
                  tiles={tiles}
                  ratio={ratio}
                  ranked={key === RANKING_ROW}
                  onRemove={remove}
                  label={`${label} tiles`}
                />
              </section>
            );
          })}
      </div>
      <section className="tier-tray" aria-label="Tray">
        <h2>
          Tray <span className="muted">({(layout[TRAY] ?? []).length} in scope, not placed)</span>
        </h2>
        <TileRow
          containerKey={TRAY}
          ids={layout[TRAY] ?? []}
          tiles={tiles}
          ratio={ratio}
          ranked={false}
          onRemove={null}
          label="Tray tiles"
        />
      </section>
      <DragOverlay>
        {active && (
          <span className="tier-tile tier-tile-overlay">
            <TileView tile={active} ratio={ratio} rank={null} />
          </span>
        )}
      </DragOverlay>
    </DndContext>
  );
}
