"""Moving tiles between tiers (pure). A layout maps a tier id (None = a RANKING's single row)
to the ENTRY ids in it, in order; positions are the list indexes."""

import uuid
from collections.abc import Mapping, Sequence

type TierKey = uuid.UUID | None
type Layout = dict[TierKey, list[uuid.UUID]]


def move(
    layout: Mapping[TierKey, Sequence[uuid.UUID]],
    entry_id: uuid.UUID,
    target: TierKey,
    position: int,
) -> Layout:
    """`entry_id` taken out of wherever it is and inserted into `target` at `position`
    (clamped to the tier's length; the other tiles keep their order)."""
    result: Layout = {key: [e for e in ids if e != entry_id] for key, ids in layout.items()}
    ids = result.setdefault(target, [])
    ids.insert(max(0, min(position, len(ids))), entry_id)
    return result


def remove(layout: Mapping[TierKey, Sequence[uuid.UUID]], entry_id: uuid.UUID) -> Layout:
    """`entry_id` taken off the list (back to the candidate tray)."""
    return {key: [e for e in ids if e != entry_id] for key, ids in layout.items()}
