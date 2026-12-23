"""Setting a PICK PARTY up and finishing it: the candidate list, the cards, the SOURCE fetch
for new works, and adding the `add_to_backlog` works at the end."""

import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date

from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.covers.pipeline import open_pipeline
from mediary.covers.settings import load_cover_settings
from mediary.covers.storage import CoverStore
from mediary.library import service as library
from mediary.library.enums import Medium, Status
from mediary.library.listing import load_library
from mediary.library.quick_add import quick_add
from mediary.metadata.types import SourceError, lookup_id
from mediary.pick_party.cards import (
    Card,
    Choice,
    FetchedWork,
    Fetcher,
    NewWork,
    entry_cards,
    genres_of,
    new_work_card,
)
from mediary.pick_party.settings import load_pick_party_settings
from mediary.preferences.service import load_preferences

CANDIDATE_STATUSES = frozenset({Status.BACKLOG, Status.PAUSED})


@dataclass(frozen=True)
class Candidate:
    """An ENTRY the setup offers: Backlog or Paused, released."""

    entry_id: uuid.UUID
    title: str  # by the title-language preference
    original_title: str
    polish_title: str | None
    year: int | None
    status: Status
    priority: int | None
    pin_position: int | None
    score: float  # the PRIORITY SCORE (lower = sooner)
    thumb_url: str


def candidates(db: Session, medium: Medium, today: date | None = None) -> list[Candidate]:
    """Backlog + Paused ENTRIES of the MEDIUM, released only, pinned first (in pin order), then
    by PRIORITY SCORE, then title (design tree Q6o)."""
    library_data = load_library(db, medium=medium, today=today)
    found: list[Candidate] = []
    for group in library_data.groups:
        for sorted_item in group.items:
            item, row = sorted_item.item, library_data.rows[sorted_item.item.entry_id]
            if item.status not in CANDIDATE_STATUSES or row.unreleased:
                continue
            found.append(
                Candidate(
                    entry_id=item.entry_id,
                    title=item.title,
                    original_title=row.original_title,
                    polish_title=row.polish_title,
                    year=item.release_date.year if item.release_date else None,
                    status=item.status,
                    priority=item.priority,
                    pin_position=item.pin_position,
                    score=sorted_item.breakdown.total,
                    thumb_url=row.cover.thumb,
                )
            )
    return sorted(
        found,
        key=lambda c: (
            c.pin_position is None,
            c.pin_position or 0,
            c.score,
            c.title.casefold(),
        ),
    )


def new_work_key(work: NewWork) -> tuple[tuple[str, str], ...]:
    """Identifies a new work across setups (a "new set" reuses its card, no new fetch)."""
    return tuple(sorted(work.external_ids.items())) or (("title", work.title.casefold()),)


def build_cards(
    db: Session,
    store: CoverStore,
    medium: Medium,
    entry_ids: Sequence[uuid.UUID],
    new_works: Sequence[NewWork],
    fetcher: Fetcher,
    reuse: Sequence[Card] = (),
) -> tuple[Card, ...]:
    """The party's cards: the ticked ENTRIES in the order given, then the new works. A card in
    `reuse` with the same ENTRY or new work is kept as it is (same image, no fetch)."""
    limits = load_pick_party_settings().party
    if len(entry_ids) + len(new_works) > limits.max_items:
        raise ValueError(f"at most {limits.max_items} cards in one party")
    if len(set(entry_ids)) != len(entry_ids):
        raise ValueError("an entry is ticked twice")
    by_entry = {c.entry_id: c for c in reuse if c.entry_id is not None}
    by_new = {new_work_key(c.new_work): c for c in reuse if c.new_work is not None}
    missing = [e for e in entry_ids if e not in by_entry]
    fresh = {
        c.entry_id: c
        for c in entry_cards(
            db,
            store,
            medium,
            missing,
            load_preferences(db),
            max_genres=limits.max_genres,
            description_chars=limits.description_chars,
        )
    }
    cards: list[Card] = [by_entry.get(e) or fresh[e] for e in entry_ids]
    storage = load_cover_settings().storage
    seen: set[tuple[tuple[str, str], ...]] = set()
    for work in new_works:
        key = new_work_key(work)
        if key in seen:
            raise ValueError(f"{work.title} is added twice")
        seen.add(key)
        if work.choice is Choice.ADD_TO_BACKLOG and work.priority is None:
            raise ValueError(f"{work.title}: adding it to the backlog needs a PRIORITY")
        old = by_new.get(key)
        if old is not None:
            # Same work: keep the image, take the (possibly changed) choice and PRIORITY.
            cards.append(replace(old, new_work=work))
            continue
        fetched = fetcher(medium, work.title, work.external_ids)
        cards.append(
            new_work_card(
                medium,
                work,
                fetched,
                storage,
                max_genres=limits.max_genres,
                description_chars=limits.description_chars,
            )
        )
    if not cards:
        raise ValueError("tick at least one entry or add a work")
    return tuple(cards)


@contextmanager
def source_fetcher(sessions: sessionmaker[Session], settings: Settings) -> Iterator[Fetcher]:
    """A `Fetcher` over the MEDIUM's real SOURCES (through the HTTP cache) and the cover
    pipeline's safe download; nothing is stored in the database."""
    with open_pipeline(sessions, settings) as pipeline:

        def fetch(medium: Medium, title: str, ids: Mapping[str, str]) -> FetchedWork:
            genres: tuple[str, ...] = ()
            description: str | None = None
            hours: float | None = None
            for source in pipeline.sources.get(medium, ()):
                source_id = lookup_id(source, ids)
                if source_id is None or source.disabled_reason:
                    continue
                try:
                    found = source.details(source_id)
                except SourceError:
                    continue
                if found is None:
                    continue
                genres = genres or genres_of(found.details, 20)
                text = found.details.get("description")
                description = description or (text if isinstance(text, str) else None)
                hours = hours or found.length_hours
            first = pipeline.first_image(medium, title, ids)
            return FetchedWork(genres, description, hours, first[1] if first else None)

        yield fetch


@dataclass(frozen=True)
class Added:
    item_id: str
    title: str
    entry_id: uuid.UUID
    work_id: uuid.UUID


@dataclass(frozen=True)
class Skipped:
    item_id: str
    title: str
    reason: str
    entry_id: uuid.UUID | None  # the ENTRY that already has it


def add_to_backlog(
    sessions: sessionmaker[Session], medium: Medium, cards: Sequence[Card], today: date
) -> tuple[list[Added], list[Skipped]]:
    """Every `add_to_backlog` new work becomes a Backlog ENTRY with its PRIORITY through the
    QUICK-ADD path (each in its own transaction); one already in the library is skipped and
    named. `one_time` works are never written."""
    added: list[Added] = []
    skipped: list[Skipped] = []
    for card in cards:
        work = card.new_work
        if work is None or work.choice is not Choice.ADD_TO_BACKLOG:
            continue
        new = library.NewWork(
            medium=medium,
            title=work.title,
            polish_title=work.polish_title,
            release_date=work.release_date,
            release_precision=work.release_precision,
            external_ids=work.external_ids,
            priority=work.priority,
        )
        try:
            with sessions.begin() as db:
                entry = quick_add(db, new, None, today)
                added.append(Added(card.item_id, work.title, entry.id, entry.work_id))
        except library.DuplicateWorkError as error:
            skipped.append(Skipped(card.item_id, work.title, str(error), error.entry_id))
    return added, skipped
