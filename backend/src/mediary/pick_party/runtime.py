"""What the running app holds for PICK PARTY: the store, the guest listener and the way new
works are fetched. One per app (`app.state.pick_party`); everything goes on a restart."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.pick_party.cards import Fetcher
from mediary.pick_party.guest import create_guest_app
from mediary.pick_party.listener import GuestListener
from mediary.pick_party.settings import load_pick_party_settings
from mediary.pick_party.setup import source_fetcher
from mediary.pick_party.store import PartyStore

GUEST_DIST = "guest"  # frontend/dist/guest/: the guest page's own build (stage 44)

type FetcherFactory = Callable[[sessionmaker[Session], Settings], AbstractContextManager[Fetcher]]


@dataclass
class PickPartyRuntime:
    store: PartyStore
    listener: GuestListener
    public_url: str
    guest_port: int
    fetcher: FetcherFactory = source_fetcher

    @classmethod
    def from_settings(cls, settings: Settings) -> "PickPartyRuntime":
        limits = load_pick_party_settings()
        config = settings.pick_party
        store = PartyStore(config.lifetime_minutes * 60, limits.party.max_parties)
        page_dir = settings.frontend_dist / GUEST_DIST
        listener = GuestListener(
            lambda: create_guest_app(store, config.public_url, page_dir),
            config.guest_port,
            store,
            limits.party.sweep_seconds,
        )
        return cls(store, listener, config.public_url, config.guest_port)

    def guest_url(self, token: str) -> str:
        base = self.public_url.rstrip("/") or f"http://127.0.0.1:{self.guest_port}"
        return f"{base}/p/{token}/"

    def close(self) -> None:
        self.store.clear()
        self.listener.stop()
