"""Golden parity with the boss spreadsheet (skipped when local_files/Gaming backlog.xlsx is absent).

Imports the real boss sheets, computes the statistics and compares them with the values the
spreadsheet cached in `Statystyki`, `Progresja`, `FS Bosses - Panel` and `FS Bosses - Explorer`
(tolerance 1e-6). The Panel's sentences are rebuilt from the structured answers with the sheet's
own wording.
"""

import uuid
from collections.abc import Mapping, Sequence

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mediary.db import create_db_engine, database_url, session_factory
from mediary.db.registry import load_metadata
from mediary.imports.side_dataset import run_import
from mediary.imports.spreadsheet.reader import CellValue, open_workbook
from mediary.side_datasets import service
from mediary.side_datasets.stats import (
    ALL,
    GROUP_PREFIX,
    SideDatasetStats,
    SideExplorer,
    SidePerspectiveQuestions,
    SideRanking,
    SideSummaryStats,
    compute_stats,
    explore,
)
from tests.conftest import REAL_SPREADSHEET

TOLERANCE = 1e-6
STATS_COLUMNS = {  # Statystyki column → SideSummaryStats field
    "D": "mean", "E": "median", "F": "n", "G": "q1", "H": "q3", "I": "sd", "J": "se",
    "K": "min", "L": "max", "M": "share_top", "N": "share_bottom", "O": "ci_low",
    "P": "ci_high", "R": "meets_threshold", "S": "near_highest", "T": "near_lowest",
}  # fmt: skip
DISTRIBUTION_COLUMNS = ["W", "X", "Y", "Z", "AA", "AB"]
SUBJECT_COLUMNS = ["B", "C", "D", "E", "F", "G", "H"]  # Progresja: one column per game slot
COUNT_COLUMNS = ["M", "N", "O", "P", "Q", "R", "S"]

type Cells = Mapping[str, CellValue]
type Golden = tuple[SideDatasetStats, SideExplorer, Mapping[str, Cells]]


def _sheet(name: str) -> dict[str, CellValue]:
    with open_workbook(REAL_SPREADSHEET) as workbook:
        return {
            f"{column}{row.number}": value
            for row in workbook.rows(name)
            for column, value in row.cells.items()
        }


def _same(expected: CellValue | None, actual: float | int | bool | None, where: str) -> None:
    """A sheet blank ("") or error (#N/A) is None; booleans may be cached as 0 / 1."""
    if expected in ("", "#N/A", None):
        assert actual is None, f"{where}: expected blank, got {actual!r}"
    elif isinstance(actual, bool):
        assert bool(expected) == actual, f"{where}: expected {expected!r}, got {actual!r}"
    else:
        assert isinstance(expected, float), f"{where}: unexpected cell {expected!r}"
        assert actual is not None, f"{where}: expected {expected}, got None"
        assert abs(expected - actual) <= TOLERANCE, f"{where}: expected {expected}, got {actual}"


def _verdict(clear: bool | None) -> str:
    return "" if clear is None else ("tak" if clear else "w granicach błędu")


def _number(value: float) -> str:
    """The sheet's ROUND(x, 2) & "" text."""
    return f"{round(value, 2):g}"


@pytest.fixture(scope="module")
def golden(tmp_path_factory: pytest.TempPathFactory) -> Golden:
    engine = create_db_engine(database_url(tmp_path_factory.mktemp("data")))
    load_metadata().create_all(engine)
    sessions: sessionmaker[Session] = session_factory(engine)
    try:
        result = run_import(sessions, REAL_SPREADSHEET, dry_run=False)
        with sessions() as db:
            assert result.dataset_id is not None
            dataset = service.get_dataset(db, result.dataset_id)
            assert dataset is not None
            data = service.stats_input(db, dataset)
    finally:
        engine.dispose()
    sheets = {
        name: _sheet(name)
        for name in ("Statystyki", "Progresja", "FS Bosses - Panel", "FS Bosses - Explorer")
    }
    explorer_subject = next(
        s.id for s in data.subjects if s.label == sheets["FS Bosses - Panel"]["B119"]
    )
    return compute_stats(data), explore(data, explorer_subject, ALL), sheets


def _perspective_keys(stats: SideDatasetStats) -> list[str]:
    """Sheet block order: Main, Optional, All."""
    assert stats.groups[:2] == ["Main", "Optional"]  # English since stage 45 (ADR-0020)
    return [GROUP_PREFIX + "Main", GROUP_PREFIX + "Optional", ALL]


@pytest.mark.realdata
def test_statistics_tables(golden: Golden) -> None:
    stats, _, sheets = golden
    sheet = sheets["Statystyki"]
    tables = {table.perspective.key: table for table in stats.perspectives}
    assert len(stats.subjects) == 7
    for start, key in zip((5, 21, 37), _perspective_keys(stats), strict=True):
        table = tables[key]
        for offset, row in enumerate(table.rows):
            line = start + offset
            assert sheet[f"A{line}"] == stats.subjects[offset].label
            summary: SideSummaryStats = row.stats
            for column, field in STATS_COLUMNS.items():
                _same(sheet.get(f"{column}{line}"), getattr(summary, field), f"{column}{line}")
            for column, count in zip(DISTRIBUTION_COLUMNS, summary.distribution, strict=True):
                _same(sheet.get(f"{column}{line}"), count, f"{column}{line}")
        summary_row = start + 10
        _same(sheet.get(f"D{summary_row}"), table.highest, f"D{summary_row}")
        _same(sheet.get(f"J{summary_row}"), table.highest_se, f"J{summary_row}")
        _same(sheet.get(f"D{summary_row + 1}"), table.lowest, f"D{summary_row + 1}")
        _same(sheet.get(f"J{summary_row + 1}"), table.lowest_se, f"J{summary_row + 1}")


@pytest.mark.realdata
def test_comparisons_and_trends(golden: Golden) -> None:
    stats, _, sheets = golden
    sheet = sheets["Statystyki"]
    for offset, g in enumerate(stats.group_comparison):
        line = 67 + offset
        for column, value in zip(
            "CDEF", (g.mean_first, g.mean_second, g.difference, g.margin), strict=True
        ):
            _same(sheet.get(f"{column}{line}"), value, f"{column}{line}")
        assert sheet.get(f"G{line}", "") == _verdict(g.clear), f"G{line}"
    for offset, s in enumerate(stats.source_comparison):
        line = 81 + offset
        values = (s.mean_base, s.mean_dlc, s.n_base, s.n_dlc, s.difference, s.margin)
        for column, value in zip("CDEFGH", values, strict=True):
            _same(sheet.get(f"{column}{line}"), value, f"{column}{line}")
        assert sheet.get(f"I{line}", "") == _verdict(s.clear), f"I{line}"
    main, optional = stats.groups[:2]
    for offset, t in enumerate(stats.trends):
        line = 95 + offset
        fits = (t.all, t.base, t.groups[main], t.groups[optional])
        for column, fit in zip("CDEF", fits, strict=True):
            _same(sheet.get(f"{column}{line}"), fit.slope, f"{column}{line}")
        for column, fit in zip("GHIJ", fits, strict=True):
            _same(sheet.get(f"{column}{line}"), fit.r, f"{column}{line}")
        for column, fit in zip("KLMN", fits, strict=True):
            _same(sheet.get(f"{column}{line}"), fit.n, f"{column}{line}")


@pytest.mark.realdata
def test_progression(golden: Golden) -> None:
    stats, _, sheets = golden
    sheet = sheets["Progresja"]
    series = {s.perspective.key: s for s in stats.progression}
    keys = _perspective_keys(stats)
    for first_row, key in zip((6, 33, 60), (keys[2], keys[0], keys[1]), strict=True):
        progression = series[key]
        for step, x in enumerate(progression.positions):
            line = first_row + step
            _same(sheet.get(f"A{line}"), x, f"A{line}")
            for offset, progression_line in enumerate(progression.lines):
                mean_cell = f"{SUBJECT_COLUMNS[offset]}{line}"
                count_cell = f"{COUNT_COLUMNS[offset]}{line}"
                _same(sheet.get(mean_cell), progression_line.means[step], mean_cell)
                _same(sheet.get(count_cell), progression_line.counts[step], count_cell)


@pytest.mark.realdata
def test_explorer(golden: Golden) -> None:
    _, explorer, sheets = golden
    sheet = sheets["FS Bosses - Explorer"]
    assert len(explorer.points) == 27  # Bloodborne's rated bosses
    assert sheets["FS Bosses - Panel"]["D119"] == "Wszyscy"
    for point in explorer.points:
        line = 3 + point.number
        assert sheet[f"B{line}"] == point.name
        assert sheet[f"C{line}"] == point.category
        _same(sheet.get(f"D{line}"), point.rating, f"D{line}")
        _same(sheet.get(f"E{line}"), point.number_in_subject, f"E{line}")
        _same(sheet.get(f"F{line}"), point.moving_average, f"F{line}")
    assert sheet.get(f"B{4 + len(explorer.points)}", "") == ""


def _names(stats: SideDatasetStats, ids: Sequence[uuid.UUID]) -> str:
    labels = {s.id: s.short_label for s in stats.subjects}
    return ", ".join(labels[i] for i in ids)


def _mean_answer(stats: SideDatasetStats, ranking: SideRanking | None) -> str:
    assert ranking is not None
    text = f"{_names(stats, ranking.subject_ids)} ({_number(ranking.value)})"
    if ranking.within_margin:
        text += f"; w granicach błędu: {_names(stats, ranking.within_margin)}"
    return text


def _plain_answer(stats: SideDatasetStats, ranking: SideRanking | None, suffix: str = "") -> str:
    if ranking is None:
        return "—"
    sign = "+" if suffix and ranking.value > 0 else ""
    return f"{_names(stats, ranking.subject_ids)} ({sign}{_number(ranking.value)}{suffix})"


@pytest.mark.realdata
def test_panel(golden: Golden) -> None:
    stats, _, sheets = golden
    panel = sheets["FS Bosses - Panel"]
    quality = stats.quality
    _same(panel["B4"], quality.unknown_category_items, "B4")
    _same(panel["B6"], quality.unrated_items, "B6")
    _same(panel["B7"], quality.rated_items, "B7")

    questions = {q.perspective.key: q for q in stats.questions.perspectives}
    for column, key in zip("BCD", _perspective_keys(stats), strict=True):
        q: SidePerspectiveQuestions = questions[key]
        assert panel[f"{column}11"] == _mean_answer(stats, q.highest_mean), f"{column}11"
        assert panel[f"{column}12"] == _mean_answer(stats, q.lowest_mean), f"{column}12"
        assert panel[f"{column}13"] == _plain_answer(stats, q.most_consistent), f"{column}13"
        assert panel[f"{column}14"] == _plain_answer(stats, q.most_variable), f"{column}14"
        increase = _plain_answer(stats, q.biggest_increase, " pkt")
        assert panel[f"{column}15"] == increase, f"{column}15"
        without_dlc = _plain_answer(stats, q.biggest_increase_without_dlc, " pkt")
        assert panel[f"{column}16"] == without_dlc, f"{column}16"
        assert panel[f"{column}17"] == (_names(stats, q.excluded) or "—"), f"{column}17"

    g, d = stats.questions.first_group_higher, stats.questions.dlc_higher
    assert panel["B18"] == (
        f"Główni wyżej w {g.higher} z {g.compared} gier; "
        f"wyraźnie (poza 2 × błąd): w {g.clearly_higher}"  # noqa: RUF001 (the sheet's text)
    )
    assert panel["B19"] == (
        f"DLC wyżej w {d.higher} z {d.compared} gier z DLC; wyraźnie: w {d.clearly_higher} "
        "(n DLC jest małe, DLC jest zawsze na końcu gry)"
    )
    rising, base = stats.questions.rising, stats.questions.rising_without_dlc
    assert panel["B20"] == (
        f"nachylenie > 0: z DLC w {rising.higher} z {rising.compared} gier; "
        f"bez DLC w {base.higher} z {base.compared} "
        "(wzrost „z DLC” częściowo wynika z wyżej ocenianych DLC na końcu gry)"
    )
