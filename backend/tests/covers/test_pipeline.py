"""The cover pipeline with fake SOURCES and mocked HTTP (no network)."""

import io
import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import httpx
import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers import service
from mediary.covers.models import Cover
from mediary.covers.pipeline import CoverPipeline, FetchStatus
from mediary.covers.settings import load_cover_settings
from mediary.covers.storage import CoverStore, content_hash
from mediary.library.enums import Medium
from mediary.library.models import Work, WorkExternalId
from mediary.library.rules import new_entry
from mediary.metadata.http import HttpClient, load_sources_settings
from mediary.metadata.types import CoverCandidate, SourceError, WorkCandidate

CDN = "https://img.example.test"


def png(colour: str, size: tuple[int, int] = (800, 600)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeSource:
    """`details` returns a candidate with the given cover URLs; records lookups."""

    def __init__(
        self, name: str, urls: list[str], *, error: str = "", kind: str = "header"
    ) -> None:
        self.name = name
        self.urls = urls
        self.error = error
        self.kind = kind
        self.lookups: list[str] = []

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        raise AssertionError("the pipeline never searches")

    def details(self, source_id: str) -> WorkCandidate | None:
        self.lookups.append(source_id)
        if self.error:
            raise SourceError(self.name, self.error)
        covers = tuple(CoverCandidate(f"{CDN}/{url}", self.name, self.kind) for url in self.urls)
        return WorkCandidate(self.name, source_id, "Outer Wilds", covers=covers)


class FakeCdn:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.requests: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request.url.path.lstrip("/"))
        data = self.files.get(request.url.path.lstrip("/"))
        return httpx.Response(200, content=data) if data else httpx.Response(404)


@pytest.fixture
def cdn() -> FakeCdn:
    return FakeCdn()


@pytest.fixture
def http(tmp_path: Path, cdn: FakeCdn) -> Iterator[HttpClient]:
    with HttpClient(
        load_sources_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(cdn),
        clock=lambda: 0.0,
        sleep=lambda _: None,
    ) as client:
        yield client


@pytest.fixture
def store(tmp_path: Path) -> CoverStore:
    return CoverStore.for_data_dir(tmp_path / "data")


@pytest.fixture
def entry_id(sessions: sessionmaker[Session]) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(medium=Medium.GAME, original_title="Outer Wilds")
        work.external_ids.append(WorkExternalId(source="steam", value="753640"))
        work.external_ids.append(WorkExternalId(source="wikidata", value="Q55346576"))
        entry = new_entry(work)
        db.add(entry)
        db.flush()
        return entry.id


# The fake SOURCES' images come from the fake CDN, allowlisted for them like a real CDN.
_DEFAULTS = load_cover_settings()
SETTINGS = _DEFAULTS.model_copy(
    update={
        "pipeline": _DEFAULTS.pipeline.model_copy(
            update={"image_hosts": dict.fromkeys(("steam", "wikidata"), ("img.example.test",))}
        )
    }
)


def make_pipeline(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, *sources: FakeSource
) -> CoverPipeline:
    return CoverPipeline(sessions, store, http, {Medium.GAME: list(sources)}, SETTINGS)


def covers_of(sessions: sessionmaker[Session], entry_id: uuid.UUID) -> list[Cover]:
    with sessions() as db:
        return service.entry_covers(db, entry_id)


def test_fetch_takes_the_first_candidate_and_makes_it_current(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
) -> None:
    cdn.files = {"a.png": png("red"), "b.png": png("blue")}
    steam = FakeSource("steam", ["a.png", "b.png"])
    rawg = FakeSource("rawg", ["c.png"])  # the WORK has no RAWG id: never asked

    result = make_pipeline(sessions, store, http, steam, rawg).fetch(entry_id)

    assert result.status is FetchStatus.FETCHED
    assert result.message == "new cover from steam (header)"
    assert (steam.lookups, rawg.lookups, cdn.requests) == (["753640"], [], ["a.png"])
    (cover,) = covers_of(sessions, entry_id)
    assert cover.id == result.cover_id
    assert (cover.source, cover.url, cover.current) == ("steam", f"{CDN}/a.png", True)
    assert cover.original_hash == content_hash(cdn.files["a.png"])
    assert cover.derivative_key is not None
    for kind in ("full", "tile", "thumb"):
        assert store.derivative_path(kind, cover.derivative_key).is_file()


def test_refetch_never_returns_a_tried_hash_and_then_reports_exhaustion(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
) -> None:
    # b.png is the same image as a.png under another URL.
    cdn.files = {"a.png": png("red"), "b.png": png("red"), "c.png": png("green")}
    pipeline = make_pipeline(
        sessions,
        store,
        http,
        FakeSource("steam", ["a.png"]),
        FakeSource("wikidata", ["b.png", "c.png"]),
    )

    first = pipeline.fetch(entry_id)
    second = pipeline.fetch(entry_id)
    third = pipeline.fetch(entry_id)

    assert first.status is second.status is FetchStatus.FETCHED
    assert third.status is FetchStatus.EXHAUSTED
    assert third.message == "no new cover candidate for Outer Wilds; the cover is unchanged"
    covers = covers_of(sessions, entry_id)
    assert [c.url for c in covers] == [f"{CDN}/a.png", f"{CDN}/c.png"]
    assert [c.current for c in covers] == [False, True]
    # Tried URLs are not downloaded again.
    assert cdn.requests == ["a.png", "b.png", "c.png", "b.png"]


def test_rejected_cover_is_skipped_next_time(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
) -> None:
    cdn.files = {"a.png": png("red"), "b.png": png("blue")}
    pipeline = make_pipeline(sessions, store, http, FakeSource("steam", ["a.png", "b.png"]))
    pipeline.fetch(entry_id)
    with sessions.begin() as db:
        covers = service.entry_covers(db, entry_id)
        assert service.reject(covers, covers[0]) is None  # nothing left to fall back to

    views, _ = pipeline.candidates(entry_id)
    result = pipeline.fetch(entry_id)

    assert [(v.candidate.url[-5:], v.tried, v.rejected) for v in views] == [
        ("a.png", True, True),
        ("b.png", False, False),
    ]
    assert result.status is FetchStatus.FETCHED
    covers = covers_of(sessions, entry_id)
    assert [(c.url, c.rejected, c.current) for c in covers] == [
        (f"{CDN}/a.png", True, False),
        (f"{CDN}/b.png", False, True),
    ]
    assert cdn.requests == ["a.png", "b.png"]


def test_exhausted_without_ids_says_to_enrich(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient
) -> None:
    with sessions.begin() as db:
        entry = new_entry(Work(medium=Medium.GAME, original_title="Bokura"))
        db.add(entry)
        db.flush()
        entry_id = entry.id

    result = make_pipeline(sessions, store, http, FakeSource("steam", ["a.png"])).fetch(entry_id)

    assert result.status is FetchStatus.EXHAUSTED
    assert result.message.endswith("(the work has no source IDs yet: run enrichment first)")


def test_source_errors_and_failed_downloads_fall_through(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
) -> None:
    cdn.files = {"good.png": png("red"), "junk.png": b"not an image"}
    pipeline = make_pipeline(
        sessions,
        store,
        http,
        FakeSource("steam", [], error="HTTP 500"),
        FakeSource("wikidata", ["gone.png", "junk.png", "good.png"]),
    )

    result = pipeline.fetch(entry_id)

    assert result.status is FetchStatus.FETCHED
    assert result.message == "new cover from wikidata (header)"
    assert result.warnings[0] == "steam: HTTP 500"
    assert result.warnings[1] == f"download failed: HTTP 404 ({CDN}/gone.png)"
    assert result.warnings[2].startswith("unusable image: not a readable image")


def test_choose_a_candidate_or_an_earlier_cover(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
) -> None:
    cdn.files = {"a.png": png("red"), "b.png": png("blue"), "c.png": png("green")}
    pipeline = make_pipeline(
        sessions, store, http, FakeSource("steam", ["a.png", "b.png", "c.png"])
    )
    pipeline.fetch(entry_id)

    chosen = pipeline.fetch(entry_id, f"{CDN}/c.png")
    back = pipeline.fetch(entry_id, f"{CDN}/a.png")
    stranger = pipeline.fetch(entry_id, "https://elsewhere.test/x.png")

    assert chosen.status is FetchStatus.FETCHED
    assert back.message == "earlier cover chosen"
    assert stranger.status is FetchStatus.FAILED
    covers = covers_of(sessions, entry_id)
    assert [(c.url[-5:], c.current) for c in covers] == [("a.png", True), ("c.png", False)]
    assert cdn.requests == ["a.png", "c.png"]


def test_bulk_refetch_reports_each_entry(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
) -> None:
    cdn.files = {"a.png": png("red")}
    pipeline = make_pipeline(sessions, store, http, FakeSource("steam", ["a.png"]))
    progress: list[float] = []
    missing = uuid.uuid4()

    results = pipeline.bulk_refetch(
        [entry_id, entry_id, missing], lambda share, _: progress.append(share)
    )

    assert [r.status for r in results] == [
        FetchStatus.FETCHED,
        FetchStatus.EXHAUSTED,
        FetchStatus.FAILED,
    ]
    assert results[2].as_dict()["message"] == "entry not found"
    assert progress == [pytest.approx(1 / 3), pytest.approx(2 / 3), 1.0]
    with sessions() as db:
        assert len(db.scalars(select(Cover)).all()) == 1


class RedirectingSource(FakeSource):
    """Candidates with full URLs (not under the fake CDN)."""

    def details(self, source_id: str) -> WorkCandidate | None:
        covers = tuple(CoverCandidate(url, self.name, "header") for url in self.urls)
        return WorkCandidate(self.name, source_id, "Outer Wilds", covers=covers)


def test_unsafe_candidates_and_redirects_are_skipped_for_the_next_one(
    sessions: sessionmaker[Session], store: CoverStore, entry_id: uuid.UUID, tmp_path: Path
) -> None:
    good = png("green")
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        redirects = {
            "/to-local": "http://127.0.0.1:8765/api/backups",
            "/to-loopback-https": "https://127.0.0.1/x.png",
            "/to-stranger": "https://evil.example/x.png",
            "/to-http": "http://img.example.test/good.png",
        }
        if request.url.path in redirects:
            return httpx.Response(302, headers={"Location": redirects[request.url.path]})
        return httpx.Response(200, content=good)

    candidates = [
        "http://img.example.test/plain-http.png",
        "https://evil.example/not-allowlisted.png",
        f"{CDN}/to-local",
        f"{CDN}/to-loopback-https",
        f"{CDN}/to-stranger",
        f"{CDN}/to-http",
        f"{CDN}/good.png",
    ]
    with HttpClient(
        load_sources_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(answer),
        sleep=lambda _: None,
    ) as http:
        source = RedirectingSource("steam", candidates)
        result = make_pipeline(sessions, store, http, source).fetch(entry_id)

    assert result.status is FetchStatus.FETCHED
    (cover,) = covers_of(sessions, entry_id)
    assert cover.url == f"{CDN}/good.png"
    # Nothing outside the allowlisted https CDN was ever requested.
    assert all(url.startswith(CDN) for url in asked)
    assert len(result.warnings) == 6
    assert all(warning.startswith("download refused") for warning in result.warnings)


def test_an_oversized_image_stops_early_and_the_next_candidate_is_used(
    sessions: sessionmaker[Session], store: CoverStore, entry_id: uuid.UUID, tmp_path: Path
) -> None:
    limit = SETTINGS.pipeline.max_image_bytes
    good = png("green")
    sent: list[int] = []

    def endless() -> Iterator[bytes]:
        chunk = b"\0" * 1_000_000
        for _ in range(limit // len(chunk) + 50):
            sent.append(len(chunk))
            yield chunk

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/declared.png":
            return httpx.Response(200, headers={"Content-Length": str(limit + 1)}, content=b"x")
        if request.url.path == "/streamed.png":
            return httpx.Response(200, content=endless())
        return httpx.Response(200, content=good)

    with HttpClient(
        load_sources_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(answer),
        sleep=lambda _: None,
    ) as http:
        source = FakeSource("steam", ["declared.png", "streamed.png", "good.png"])
        result = make_pipeline(sessions, store, http, source).fetch(entry_id)

    assert result.status is FetchStatus.FETCHED
    assert sum(sent) <= limit + 1_000_000  # stopped at the cap, not at the end
    assert [w.split(":")[0] for w in result.warnings] == ["download refused"] * 2


def test_a_decompression_bomb_is_skipped_without_failing_the_job(
    sessions: sessionmaker[Session],
    store: CoverStore,
    entry_id: uuid.UUID,
    tmp_path: Path,
    cdn: FakeCdn,
    http: HttpClient,
) -> None:
    cdn.files = {"bomb.png": png("white", (60_000, 1_000)), "good.png": png("green")}

    source = FakeSource("steam", ["bomb.png", "good.png"])
    result = make_pipeline(sessions, store, http, source).fetch(entry_id)

    assert result.status is FetchStatus.FETCHED
    assert "unusable image" in result.warnings[0]
    assert "pixels" in result.warnings[0]


@pytest.mark.parametrize(("kind", "flagged"), [("header", False), ("background", True)])
def test_a_screenshot_like_kind_always_goes_to_check(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
    kind: str,
    flagged: bool,
) -> None:
    """Round 4 (K.3): a RAWG background is often an in-game shot, even when it crops well."""
    cdn.files = {"a.png": png("red")}  # already 4:3: only resized, a confident crop
    result = make_pipeline(sessions, store, http, FakeSource("steam", ["a.png"], kind=kind)).fetch(
        entry_id
    )

    assert result.status is FetchStatus.FETCHED
    (cover,) = covers_of(sessions, entry_id)
    assert cover.to_check is flagged


# --- stage 46: lazy SOURCES and resolved IDs ---------------------------------------------


class ResolvingSource(FakeSource):
    """A SOURCE found by title + year (SteamGridDB): records what it was asked."""

    def __init__(self, name: str, urls: list[str], found: str | None) -> None:
        super().__init__(name, urls, kind="grid_landscape")
        self.found = found
        self.resolved: list[tuple[str, int | None]] = []

    def resolve(self, title: str, year: int | None, polish_title: str | None = None) -> str | None:
        self.resolved.append((title, year))
        return self.found


def pipeline_for(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, *sources: FakeSource
) -> CoverPipeline:
    hosts = {source.name: ("img.example.test",) for source in sources}
    settings = SETTINGS.model_copy(
        update={"pipeline": SETTINGS.pipeline.model_copy(update={"image_hosts": hosts})}
    )
    return CoverPipeline(sessions, store, http, {Medium.GAME: list(sources)}, settings)


def add_game(sessions: sessionmaker[Session], ids: dict[str, str], year: int = 2005) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(medium=Medium.GAME, original_title="Need for Speed: Most Wanted")
        work.release_date = date(year, 11, 15)
        for source, value in ids.items():
            work.external_ids.append(WorkExternalId(source=source, value=value))
        entry = new_entry(work)
        db.add(entry)
        db.flush()
        return entry.id


def ids_of(sessions: sessionmaker[Session], entry_id: uuid.UUID) -> dict[str, str]:
    with sessions() as db:
        entry = service.load_entry(db, entry_id)
        return {ext.source: ext.value for ext in entry.work.external_ids}


def test_a_working_steam_image_asks_no_later_source(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, cdn: FakeCdn
) -> None:
    entry_id = add_game(sessions, {"steam": "1", "rawg": "nfs"})
    cdn.files = {"steam.png": png("red"), "grid.png": png("blue")}
    steam = FakeSource("steam", ["steam.png"])
    grid = ResolvingSource("steamgriddb", ["grid.png"], "5258915")
    rawg = FakeSource("rawg", ["bg.png"], kind="background")

    result = pipeline_for(sessions, store, http, steam, grid, rawg).fetch(entry_id)

    assert result.message == "new cover from steam (header)"
    assert (grid.resolved, grid.lookups, rawg.lookups) == ([], [], [])


def test_a_game_without_steam_gets_a_resolved_grid_before_rawg(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, cdn: FakeCdn
) -> None:
    entry_id = add_game(sessions, {"rawg": "nfs"})
    cdn.files = {"grid.png": png("blue"), "bg.png": png("green")}
    grid = ResolvingSource("steamgriddb", ["grid.png"], "5258915")
    rawg = FakeSource("rawg", ["bg.png"], kind="background")
    pipeline = pipeline_for(sessions, store, http, FakeSource("steam", []), grid, rawg)

    result = pipeline.fetch(entry_id)

    assert result.message == "new cover from steamgriddb (grid_landscape)"
    assert grid.resolved == [("Need for Speed: Most Wanted", 2005)]
    assert (grid.lookups, rawg.lookups) == (["5258915"], [])
    assert ids_of(sessions, entry_id)["steamgriddb"] == "5258915"
    # The stored ID is used next time: no second search.
    pipeline.fetch(entry_id)
    assert len(grid.resolved) == 1
    assert rawg.lookups == ["nfs"]  # the grid was tried, so RAWG comes next


def test_no_resolved_match_falls_through_to_rawg(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, cdn: FakeCdn
) -> None:
    entry_id = add_game(sessions, {"rawg": "nfs"})
    cdn.files = {"bg.png": png("green")}
    grid = ResolvingSource("steamgriddb", ["grid.png"], None)
    rawg = FakeSource("rawg", ["bg.png"], kind="background")

    result = pipeline_for(sessions, store, http, grid, rawg).fetch(entry_id)

    assert result.message == "new cover from rawg (background)"
    assert "steamgriddb" not in ids_of(sessions, entry_id)


def test_a_resolved_id_another_work_owns_is_neither_stored_nor_used(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, cdn: FakeCdn
) -> None:
    add_game(sessions, {"steamgriddb": "5258915"})
    entry_id = add_game(sessions, {"rawg": "nfs"})
    cdn.files = {"grid.png": png("blue"), "bg.png": png("green")}
    grid = ResolvingSource("steamgriddb", ["grid.png"], "5258915")
    rawg = FakeSource("rawg", ["bg.png"], kind="background")

    result = pipeline_for(sessions, store, http, grid, rawg).fetch(entry_id)

    assert result.message == "new cover from rawg (background)"
    assert any("already belongs to another work" in w for w in result.warnings)
    assert grid.lookups == []


def test_choose_another_lists_every_source(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, cdn: FakeCdn
) -> None:
    entry_id = add_game(sessions, {"steam": "1", "rawg": "nfs"})
    steam = FakeSource("steam", ["steam.png"])
    grid = ResolvingSource("steamgriddb", ["grid.png"], "5258915")
    rawg = FakeSource("rawg", ["bg.png"], kind="background")

    views, _ = pipeline_for(sessions, store, http, steam, grid, rawg).candidates(entry_id)

    assert [view.candidate.source for view in views] == ["steam", "steamgriddb", "rawg"]


def test_replace_source_keeps_the_cover_unless_another_source_gives_one(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, cdn: FakeCdn
) -> None:
    cdn.files = {"bg.png": png("green"), "bg2.png": png("olive"), "grid.png": png("blue")}
    rawg = FakeSource("rawg", ["bg.png", "bg2.png"], kind="background")
    no_grid = ResolvingSource("steamgriddb", ["grid.png"], None)
    stuck = add_game(sessions, {"rawg": "nfs"})
    pipeline_for(sessions, store, http, no_grid, rawg).fetch(stuck)
    (first,) = covers_of(sessions, stuck)

    outcome = pipeline_for(sessions, store, http, no_grid, rawg).replace_source(stuck, "rawg")

    assert outcome == "kept (only rawg images left)"
    current = [cover for cover in covers_of(sessions, stuck) if cover.current]
    assert [cover.id for cover in current] == [first.id]

    grid = ResolvingSource("steamgriddb", ["grid.png"], "5258915")
    outcome = pipeline_for(sessions, store, http, grid, rawg).replace_source(stuck, "rawg")
    assert outcome == "new cover from steamgriddb"
