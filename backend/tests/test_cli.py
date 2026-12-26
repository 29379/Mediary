"""The CLI on a console that can't encode every character (stage 51)."""

import io
import sys

import pytest

from mediary import cli


def test_help_does_not_crash_on_a_cp1252_console(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--help"])
    console.flush()
    assert exit_info.value.code == 0
    assert b"import review" in raw.getvalue()  # the line whose arrow used to crash
