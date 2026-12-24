"""The in-memory PICK PARTY store (design tree Q6h): no table, no file.

A party is forgotten `lifetime` after it started, whatever happens in it (the owner's choice,
K.37, beta round: 15 minutes by default), on finish, on "End party", or on a restart
(the store is a plain object on the running app). At most `max_parties` exist at once. Every
read or change of a party happens under the store's one lock (`store.lock`), so the owner's
requests and the guest listener's never interleave inside a party.
"""

import enum
import hmac
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from mediary.library.enums import Medium
from mediary.pick_party.cards import Card
from mediary.pick_party.rules import Agreement, JointRow, Tier, Vote

TOKEN_BYTES = 16  # 128 bits


class Side(enum.StrEnum):
    OWNER = "owner"
    GUEST = "guest"

    @property
    def other(self) -> "Side":
        return Side.GUEST if self is Side.OWNER else Side.OWNER


class Phase(enum.StrEnum):
    SWIPE = "swipe"
    TIERS = "tiers"
    RESULT = "result"  # a JOINT TIER LIST (one survivor: a one-tile S list)
    NO_MATCH = "no_match"  # nothing survived SWIPE


@dataclass
class Party:
    """One party's whole state. Mutated only under the store's lock."""

    id: uuid.UUID
    token: str
    medium: Medium
    cards: tuple[Card, ...]
    started: float  # the store's clock when it was created; it lives `lifetime` from then
    phase: Phase = Phase.SWIPE
    round: int = 1  # SWIPE rounds started (a "new set" after no match adds one)
    seat: str | None = None  # the guest device's seat secret (its cookie)
    votes: dict[Side, dict[str, Vote]] = field(
        default_factory=lambda: {Side.OWNER: {}, Side.GUEST: {}}
    )
    tiers: dict[Side, dict[str, Tier]] = field(
        default_factory=lambda: {Side.OWNER: {}, Side.GUEST: {}}
    )
    tiers_done: set[Side] = field(default_factory=set)
    survivors: tuple[str, ...] = ()
    agreements: dict[str, Agreement] = field(default_factory=dict)
    result: tuple[JointRow, ...] | None = None
    png: bytes | None = None  # the result's PNG, drawn once

    def card(self, item_id: str) -> Card | None:
        return next((c for c in self.cards if c.item_id == item_id), None)

    def item_ids(self) -> tuple[str, ...]:
        return tuple(c.item_id for c in self.cards)


class PartyLimitError(RuntimeError):
    """Too many parties at once."""


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def same_secret(given: str, expected: str) -> bool:
    """Constant-time comparison of two secrets (tokens, seat cookies)."""
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


class PartyStore:
    def __init__(
        self,
        lifetime_seconds: float,
        max_parties: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.lifetime_seconds = lifetime_seconds
        self.max_parties = max_parties
        self.clock = clock
        self.lock = threading.RLock()
        self._parties: dict[uuid.UUID, Party] = {}

    def create(self, medium: Medium, cards: tuple[Card, ...]) -> Party:
        with self.lock:
            self.sweep()
            if len(self._parties) >= self.max_parties:
                raise PartyLimitError(
                    f"at most {self.max_parties} parties at once: end one before starting another"
                )
            party = Party(uuid.uuid4(), new_token(), medium, cards, self.clock())
            self._parties[party.id] = party
            return party

    def get(self, party_id: uuid.UUID) -> Party | None:
        """The live party, or None."""
        with self.lock:
            self.sweep()
            return self._parties.get(party_id)

    def by_token(self, token: str) -> Party | None:
        """The live party whose guest token this is (compared in constant time)."""
        with self.lock:
            self.sweep()
            found = None
            for party in self._parties.values():
                if same_secret(token, party.token):
                    found = party
            return found

    def live(self) -> list[Party]:
        """The live parties, oldest first (the owner resumes one after a reload, K.37)."""
        with self.lock:
            self.sweep()
            return sorted(self._parties.values(), key=lambda party: party.started)

    def seconds_left(self, party: Party) -> int:
        """Whole seconds until the party is forgotten (0 when due)."""
        return max(0, int(party.started + self.lifetime_seconds - self.clock()))

    def remove(self, party_id: uuid.UUID) -> bool:
        with self.lock:
            return self._parties.pop(party_id, None) is not None

    def sweep(self) -> list[uuid.UUID]:
        """Forget the parties older than their lifetime; returns their ids."""
        with self.lock:
            now = self.clock()
            gone = [
                pid for pid, p in self._parties.items() if now - p.started > self.lifetime_seconds
            ]
            for pid in gone:
                del self._parties[pid]
            return gone

    def clear(self) -> None:
        with self.lock:
            self._parties.clear()

    def __len__(self) -> int:
        with self.lock:
            return len(self._parties)

    @contextmanager
    def locked(self) -> Iterator[None]:
        with self.lock:
            yield
