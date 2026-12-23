from pathlib import Path
from typing import Any

import pytest

from mediary import cli
from mediary.config import ApiKeys
from mediary.metadata.games import game_sources
from mediary.metadata.http import HttpClient
from mediary.metadata.types import SourceError, WorkCandidate

NO_KEYS = ApiKeys(rawg="", tmdb="", steam="", discogs="")


def test_sources_in_readme_order(http: HttpClient) -> None:
    sources = game_sources(http, NO_KEYS)
    assert [s.name for s in sources] == ["steam", "rawg", "wikidata", "hltb"]
    assert [s.name for s in sources if s.disabled_reason] == ["rawg"]


class FakeSource:
    def __init__(self, name: str, result: list[WorkCandidate] | Exception, off: str = "") -> None:
        self.name = name
        self.result = result
        self.off = off

    @property
    def disabled_reason(self) -> str | None:
        return self.off or None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        if isinstance(self.result, Exception):
            raise self.result
        return self.result[:limit]

    def details(self, source_id: str) -> WorkCandidate | None:
        return None


def test_cli_meta_search_prints_each_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    game = WorkCandidate(
        source="hltb",
        source_id="57527",
        title="Outer Wilds",
        external_ids={"hltb": "57527"},
        length_hours=17.1,
    )
    sources = [
        FakeSource("steam", SourceError("steam", "HTTP 503")),
        FakeSource("rawg", [], off="no RAWG key"),
        FakeSource("wikidata", []),
        FakeSource("hltb", [game]),
    ]

    def fake_sources(*_: Any) -> list[FakeSource]:
        return sources

    monkeypatch.setenv("MEDIARY_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "game_sources", fake_sources)
    cli.main(["meta", "search", "game", "Outer Wilds"])

    out = capsys.readouterr().out
    assert "error: steam: HTTP 503" in out
    assert "disabled: no RAWG key" in out
    assert "no candidates" in out
    assert "Outer Wilds (?) | hltb=57527 | 17.1 h | 0 cover candidates" in out
