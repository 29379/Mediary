# ruff: noqa: F811  (pytest fixtures imported from test_pipeline are redefined as parameters)
"""PROTECTED entries and the cover pipeline (stage 48, ADR-0023): bulk jobs leave them alone,
and a resolved SOURCE ID is never stored on a protected WORK."""

import uuid

from sqlalchemy.orm import Session, sessionmaker

from mediary.covers.pipeline import FetchStatus
from mediary.covers.storage import CoverStore
from mediary.metadata.http import HttpClient
from tests.covers.test_pipeline import (  # noqa: F401 (fixtures)
    FakeCdn,
    FakeSource,
    ResolvingSource,
    add_game,
    cdn,
    entry_id,
    http,
    ids_of,
    make_pipeline,
    pipeline_for,
    png,
    store,
)
from tests.protection_helpers import entry_data, set_protected


def test_bulk_refetch_skips_a_protected_entry(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
) -> None:
    cdn.files = {"a.png": png("red")}
    pipeline = make_pipeline(sessions, store, http, FakeSource("steam", ["a.png"]))
    set_protected(sessions, True)
    before = entry_data(sessions)

    [result] = pipeline.bulk_refetch([entry_id])

    assert result.status is FetchStatus.PROTECTED
    assert entry_data(sessions) == before
    # Control: unprotected, the same job fetches a cover.
    set_protected(sessions, False)
    assert pipeline.bulk_refetch([entry_id])[0].status is FetchStatus.FETCHED


def test_refetch_by_source_skips_a_protected_entry(
    sessions: sessionmaker[Session],
    store: CoverStore,
    http: HttpClient,
    cdn: FakeCdn,
    entry_id: uuid.UUID,
) -> None:
    cdn.files = {"a.png": png("red")}
    pipeline = make_pipeline(sessions, store, http, FakeSource("steam", ["a.png"]))
    set_protected(sessions, True)
    before = entry_data(sessions)

    assert pipeline.replace_source(entry_id, "rawg") == "protected"
    assert entry_data(sessions) == before


def test_a_resolved_id_is_used_but_not_stored_on_a_protected_work(
    sessions: sessionmaker[Session], store: CoverStore, http: HttpClient, cdn: FakeCdn
) -> None:
    """The owner's own Fetch on the Cover tab still works; the WORK's IDs stay as they are."""
    entry = add_game(sessions, {"rawg": "nfs"})
    cdn.files = {"grid.png": png("blue")}
    grid = ResolvingSource("steamgriddb", ["grid.png"], "5258915")
    set_protected(sessions, True)

    result = pipeline_for(sessions, store, http, FakeSource("steam", []), grid).fetch(entry)

    assert result.status is FetchStatus.FETCHED
    assert ids_of(sessions, entry) == {"rawg": "nfs"}
