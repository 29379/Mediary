from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from mediary.db import NotMigratedError, create_db_engine, database_url, require_migrated
from mediary.db.registry import load_metadata

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return database_url(tmp_path)


@pytest.fixture
def alembic_config(db_url: str) -> Config:
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("sqlalchemy.url", db_url)
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture
def engine(db_url: str) -> Engine:
    return create_db_engine(db_url)


def test_upgrade_creates_every_table(alembic_config: Config, engine: Engine) -> None:
    command.upgrade(alembic_config, "head")

    tables = set(inspect(engine).get_table_names())
    assert set(load_metadata().tables) <= tables
    engine.dispose()


def test_migrations_match_the_models(alembic_config: Config, engine: Engine) -> None:
    command.upgrade(alembic_config, "head")

    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), load_metadata())
    engine.dispose()
    assert diff == []


def test_downgrade_round_trip(alembic_config: Config, engine: Engine) -> None:
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")

    assert set(inspect(engine).get_table_names()) == {"alembic_version"}

    command.upgrade(alembic_config, "head")
    assert "entries" in inspect(engine).get_table_names()
    engine.dispose()


def test_require_migrated_refuses_a_database_behind_head(
    alembic_config: Config, engine: Engine
) -> None:
    with pytest.raises(NotMigratedError, match="not migrated"):
        require_migrated(engine)  # empty database

    command.upgrade(alembic_config, "head")
    require_migrated(engine)

    command.downgrade(alembic_config, "-1")
    with pytest.raises(NotMigratedError, match=r"\(at \d{4}, latest \d{4}\)"):
        require_migrated(engine)
    engine.dispose()


def test_0009_adds_library_order_and_moves_spreadsheet_defaults(
    alembic_config: Config, engine: Engine
) -> None:
    """S9.1: the new default policy, with the weights the user tuned on the old one."""
    import json

    from sqlalchemy import text

    from mediary.sorting.settings import load_sort_defaults

    command.upgrade(alembic_config, "0008")
    old_config = {
        "groups": [],
        "sort": [{"key": "score", "descending": False}],
        "weights": {"length": 0.2, "priority": 1.5, "owned": 0.0},
    }
    with engine.begin() as connection:
        for policy_id, name in [("a" * 32, "Spreadsheet order"), ("b" * 32, "Mine")]:
            connection.execute(
                text(
                    "INSERT INTO sort_policies (id, name, config, created_at, updated_at)"
                    " VALUES (:id, :name, :config, '2026-01-01', '2026-01-01')"
                ),
                {"id": policy_id, "name": name, "config": json.dumps(old_config)},
            )
        for scope, policy_id in [("all", "a" * 32), ("game", "a" * 32), ("film", "b" * 32)]:
            connection.execute(
                text(
                    "INSERT INTO sort_policy_defaults (id, scope, policy_id, created_at,"
                    " updated_at) VALUES (:id, :scope, :policy, '2026-01-01', '2026-01-01')"
                ),
                {"id": scope.ljust(32, "0"), "scope": scope, "policy": policy_id},
            )

    command.upgrade(alembic_config, "head")
    with engine.connect() as connection:
        new_id, raw = connection.execute(
            text("SELECT id, config FROM sort_policies WHERE name = 'Library order'")
        ).one()
        scopes = dict(
            connection.execute(text("SELECT scope, policy_id FROM sort_policy_defaults")).all()
        )
    config = json.loads(raw)
    assert scopes == {"all": new_id, "game": new_id, "film": "b" * 32}
    assert config["weights"]["length"] == 0.2  # carried over
    [seeded] = [spec for spec in load_sort_defaults().policy if spec.name == "Library order"]
    assert config["groups"] == seeded.config().model_dump(mode="json")["groups"]
    assert config["groups"][0]["key"] == "in_progress"

    command.downgrade(alembic_config, "0008")
    with engine.connect() as connection:
        scopes = dict(
            connection.execute(text("SELECT scope, policy_id FROM sort_policy_defaults")).all()
        )
        names = set(connection.execute(text("SELECT name FROM sort_policies")).scalars())
    assert scopes == {"all": "a" * 32, "game": "a" * 32, "film": "b" * 32}
    assert names == {"Spreadsheet order", "Mine"}
    engine.dispose()


def test_0010_prunes_only_empty_yearly_periods(alembic_config: Config, engine: Engine) -> None:
    """S17.8 (round 2): an empty "1900" goes; used yearly and custom periods stay."""
    from sqlalchemy import text

    command.upgrade(alembic_config, "0009")
    with engine.begin() as connection:
        for period_id, name, kind in [
            ("a" * 32, "1900", "yearly"),
            ("b" * 32, "2025", "yearly"),
            ("c" * 32, "Childhood", "custom"),
        ]:
            connection.execute(
                text(
                    "INSERT INTO periods (id, name, kind, created_at, updated_at)"
                    " VALUES (:id, :name, :kind, '2026-01-01', '2026-01-01')"
                ),
                {"id": period_id, "name": name, "kind": kind},
            )
        connection.execute(
            text(
                "INSERT INTO works (id, medium, original_title, release_precision, details,"
                " created_at, updated_at) VALUES"
                " (:id, 'game', 'Game', 'unknown', '{}', '2026-01-01', '2026-01-01')"
            ),
            {"id": "d" * 32},
        )
        connection.execute(
            text(
                "INSERT INTO entries (id, work_id, want, custom_fields, created_at, updated_at)"
                " VALUES (:id, :work, 'no', '{}', '2026-01-01', '2026-01-01')"
            ),
            {"id": "e" * 32, "work": "d" * 32},
        )
        connection.execute(
            text(
                "INSERT INTO sessions (id, entry_id, sequence, status, start_precision,"
                " finish_precision, period_id, unsplit, created_at, updated_at) VALUES"
                " (:id, :entry, 0, 'finished', 'unknown', 'unknown', :period, 0,"
                " '2026-01-01', '2026-01-01')"
            ),
            {"id": "f" * 32, "entry": "e" * 32, "period": "b" * 32},
        )

    command.upgrade(alembic_config, "0010")
    with engine.connect() as connection:
        names = set(connection.execute(text("SELECT name FROM periods")).scalars())
    assert names == {"2025", "Childhood"}
    engine.dispose()


def test_0011_sets_buckets_and_splits_2022_2024(alembic_config: Config, engine: Engine) -> None:
    """Round 3 (periods): Childhood ends 2015, 2016-2021 appears, and the undated "2022-2024"
    sessions spread over 2022 / 2023 / 2024 by title; each ❤️ follows its session."""
    from sqlalchemy import text

    stamp = "'2026-01-01', '2026-01-01'"
    command.upgrade(alembic_config, "0010")
    with engine.begin() as connection:
        run = connection.execute
        for period_id, name, kind, start, end in [
            ("1" * 32, "Childhood", "custom", None, None),
            ("2" * 32, "2022-2024", "custom", "2022-01-01", "2024-12-31"),
            ("3" * 32, "2022", "yearly", "2022-01-01", "2022-12-31"),
        ]:
            run(
                text(
                    "INSERT INTO periods (id, name, kind, start_date, end_date, created_at,"
                    f" updated_at) VALUES (:id, :name, :kind, :start, :end, {stamp})"
                ),
                {"id": period_id, "name": name, "kind": kind, "start": start, "end": end},
            )
        run(
            text(
                "INSERT INTO works (id, medium, original_title, release_precision, details,"
                f" created_at, updated_at) VALUES ('{'d' * 32}', 'game', 'G', 'unknown', '{{}}',"
                f" {stamp})"
            )
        )
        run(
            text(
                "INSERT INTO entries (id, work_id, want, custom_fields, created_at, updated_at)"
                f" VALUES ('{'e' * 32}', '{'d' * 32}', 'no', '{{}}', {stamp})"
            )
        )
        # Sessions a-d in 2022-2024 (keys out of order), 0 already a ❤️ of 2022.
        for sequence, (letter, period) in enumerate(
            [("c", "2"), ("a", "2"), ("d", "2"), ("b", "2"), ("0", "3")]
        ):
            run(
                text(
                    "INSERT INTO sessions (id, entry_id, sequence, status, start_precision,"
                    " finish_precision, period_id, unsplit, created_at, updated_at) VALUES"
                    f" (:id, '{'e' * 32}', :seq, 'finished', 'unknown', 'unknown', :period, 0,"
                    f" {stamp})"
                ),
                {"id": letter * 32, "seq": sequence, "period": period * 32},
            )
            run(
                text(
                    "INSERT INTO import_links (id, importer, source_key, session_id, created_at,"
                    f" updated_at) VALUES (:id, 'spreadsheet', :key, :sid, {stamp})"
                ),
                {
                    "id": f"{sequence}".rjust(32, "f"),
                    "key": f"{'2022' if letter == '0' else '2022-2024'}:{letter}",
                    "sid": letter * 32,
                },
            )
        for index, (letter, period) in enumerate([("0", "3"), ("b", "2"), ("d", "2")]):
            run(
                text(
                    "INSERT INTO hof_period_favourites (id, period_id, medium, session_id,"
                    f" position, created_at, updated_at) VALUES (:id, :period, 'game', :sid, 0,"
                    f" {stamp})"
                ),
                {"id": f"{index}".rjust(32, "9"), "period": period * 32, "sid": letter * 32},
            )

    command.upgrade(alembic_config, "0011")
    with engine.connect() as connection:
        periods = {
            name: (start, end)
            for name, start, end in connection.execute(
                text("SELECT name, start_date, end_date FROM periods")
            )
        }
        placed = dict(
            connection.execute(
                text(
                    "SELECT substr(s.id, 1, 1), p.name FROM sessions s"
                    " JOIN periods p ON p.id = s.period_id"
                )
            ).all()
        )
        hearts = {
            (sid[0], name, position)
            for sid, name, position in connection.execute(
                text(
                    "SELECT f.session_id, p.name, f.position FROM hof_period_favourites f"
                    " JOIN periods p ON p.id = f.period_id"
                )
            )
        }
    assert "2022-2024" not in periods
    assert periods["Childhood"] == (None, "2015-12-31")
    assert periods["2016-2021"] == ("2016-01-01", "2021-12-31")
    # 4 sessions over 3 years by key: a, b → 2022; c → 2023; d → 2024.
    assert placed == {"a": "2022", "b": "2022", "c": "2023", "d": "2024", "0": "2022"}
    assert hearts == {("0", "2022", 0), ("b", "2022", 1), ("d", "2024", 0)}

    command.downgrade(alembic_config, "0010")
    with engine.connect() as connection:
        back = dict(
            connection.execute(
                text(
                    "SELECT substr(s.id, 1, 1), p.name FROM sessions s"
                    " JOIN periods p ON p.id = s.period_id"
                )
            ).all()
        )
    assert back == {
        "a": "2022-2024",
        "b": "2022-2024",
        "c": "2022-2024",
        "d": "2022-2024",
        "0": "2022",
    }
    engine.dispose()


def test_0012_clears_backlog_periods_and_keeps_hearts(
    alembic_config: Config, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    """Stage 30: Backlog sessions lose their PERIOD; a ❤️ on one keeps its own and is logged;
    a yearly period left empty goes, one with a played session stays. Down, then up again."""
    from sqlalchemy import text

    stamp = "'2026-01-01', '2026-01-01'"
    command.upgrade(alembic_config, "0011")
    with engine.begin() as connection:
        run = connection.execute
        for period_id, name in [("1" * 32, "2025"), ("2" * 32, "2026"), ("3" * 32, "2024")]:
            run(
                text(
                    "INSERT INTO periods (id, name, kind, created_at, updated_at)"
                    f" VALUES (:id, :name, 'yearly', {stamp})"
                ),
                {"id": period_id, "name": name},
            )
        # (letter, status, period): a/b Backlog in 2025 (the only use of 2025, b is a ❤️ of
        # 2025); c Backlog in 2026, d finished in 2026; e Backlog, the only use of 2024.
        rows = [("a", "backlog", "1"), ("b", "backlog", "1"), ("c", "backlog", "2")]
        rows += [("d", "finished", "2"), ("e", "backlog", "3")]
        for letter, status, period in rows:
            run(
                text(
                    "INSERT INTO works (id, medium, original_title, release_precision, details,"
                    f" created_at, updated_at) VALUES (:id, 'game', :title, 'unknown', '{{}}',"
                    f" {stamp})"
                ),
                {"id": letter * 32, "title": f"Game {letter}"},
            )
            run(
                text(
                    "INSERT INTO entries (id, work_id, want, custom_fields, created_at,"
                    f" updated_at) VALUES (:id, :id, 'no', '{{}}', {stamp})"
                ),
                {"id": letter * 32},
            )
            run(
                text(
                    "INSERT INTO sessions (id, entry_id, sequence, status, start_precision,"
                    " finish_precision, period_id, unsplit, created_at, updated_at) VALUES"
                    f" (:id, :id, 1, :status, 'unknown', 'unknown', :period, 0, {stamp})"
                ),
                {"id": letter * 32, "status": status, "period": period * 32},
            )
        run(
            text(
                "INSERT INTO hof_period_favourites (id, period_id, medium, session_id, position,"
                f" created_at, updated_at) VALUES (:id, :period, 'game', :sid, 0, {stamp})"
            ),
            {"id": "9" * 32, "period": "1" * 32, "sid": "b" * 32},
        )

    with caplog.at_level("INFO", logger="alembic.runtime.migration"):
        command.upgrade(alembic_config, "0012")

    def state() -> tuple[dict[str, str | None], set[str], set[tuple[str, str]]]:
        with engine.connect() as connection:
            placed = dict(
                connection.execute(
                    text(
                        "SELECT substr(s.id, 1, 1), p.name FROM sessions s"
                        " LEFT JOIN periods p ON p.id = s.period_id"
                    )
                ).all()
            )
            names = set(connection.execute(text("SELECT name FROM periods")).scalars())
            hearts = {
                (sid[0], name)
                for sid, name in connection.execute(
                    text(
                        "SELECT f.session_id, p.name FROM hof_period_favourites f"
                        " JOIN periods p ON p.id = f.period_id"
                    )
                )
            }
        return placed, names, hearts

    upgraded = state()
    assert upgraded == (
        {"a": None, "b": None, "c": None, "d": "2026", "e": None},
        {"2016-2021", "2025", "2026"},  # 2025 stays (the ❤️ names it); 2024 went
        {("b", "2025")},
    )
    assert "❤️ Game b is a Backlog session; its favourite keeps 2025" in caplog.text
    assert "cleared the PERIOD of 4 Backlog sessions" in caplog.text
    assert "1 empty yearly periods deleted" in caplog.text

    command.downgrade(alembic_config, "0011")
    assert state() == upgraded  # data only: nothing to restore
    command.upgrade(alembic_config, "0012")
    assert state() == upgraded
    engine.dispose()


def test_0013_adds_per_group_sort_and_keeps_the_user_s_weights(
    alembic_config: Config, engine: Engine
) -> None:
    """Round 4 (S30 notes): the stored "Library order" gains the group sorts, the per-medium
    weights and the rating slider; tuned weights and a user's own group sort stay; down undoes."""
    import json

    from sqlalchemy import text

    from mediary.sorting.policy import SortPolicyConfig
    from mediary.sorting.settings import load_sort_defaults

    command.upgrade(alembic_config, "0012")
    mine = {
        "groups": [
            {"key": "backlog", "label": "Backlog", "status": ["backlog"]},
            {"key": "finished", "label": "Finished", "status": ["finished"]},
        ],
        "sort": [{"key": "score", "descending": False}],
        "weights": {"length": 0.2, "priority": 1.5, "owned": 0.0},
    }
    with engine.begin() as connection:  # 0009 added "Library order"; the user tuned it
        connection.execute(
            text("UPDATE sort_policies SET config = :config WHERE name = 'Library order'"),
            {"config": json.dumps(mine)},
        )

    command.upgrade(alembic_config, "head")
    with engine.connect() as connection:
        config = json.loads(
            connection.execute(
                text("SELECT config FROM sort_policies WHERE name = 'Library order'")
            ).scalar_one()
        )
    policy = SortPolicyConfig.model_validate(config)  # the app reads it
    assert config["weights"]["length"] == 0.2  # the user's tuning stays
    assert config["quality_share"] == 0.5
    assert set(config["medium_weights"]) == {"film", "book", "album"}
    sorts = {group.key: group.sort for group in policy.groups}
    assert sorts["backlog"] is None
    assert [k.key.value for k in sorts["finished"] or ()] == ["hof", "rating"]
    [seeded] = [spec for spec in load_sort_defaults().policy if spec.name == "Library order"]
    seeded_config = seeded.config().model_dump(mode="json")
    assert config["medium_weights"] == seeded_config["medium_weights"]
    assert config["groups"][1]["sort"] == seeded_config["groups"][4]["sort"]

    command.downgrade(alembic_config, "0012")
    with engine.connect() as connection:
        config = json.loads(
            connection.execute(
                text("SELECT config FROM sort_policies WHERE name = 'Library order'")
            ).scalar_one()
        )
    assert "medium_weights" not in config and "quality_share" not in config
    assert all("sort" not in group for group in config["groups"])
    engine.dispose()


def _owned_copy(connection: Any, platform_id: str) -> None:
    """A WORK, its ENTRY and a COPY on `platform_id`, with foreign keys on (as the app has)."""
    from sqlalchemy import text

    connection.execute(text("PRAGMA foreign_keys=ON"))
    stamp = "'2026-01-01', '2026-01-01'"
    connection.execute(
        text(
            "INSERT INTO works (id, medium, original_title, release_precision, details,"
            f" created_at, updated_at) VALUES ('{'w' * 32}', 'game', 'Hades', 'unknown', '{{}}',"
            f" {stamp})"
        )
    )
    connection.execute(
        text(
            "INSERT INTO entries (id, work_id, want, custom_fields, created_at, updated_at)"
            f" VALUES ('{'e' * 32}', '{'w' * 32}', 'no', '{{}}', {stamp})"
        )
    )
    connection.execute(
        text(
            "INSERT INTO copies (id, entry_id, platform_id, format, created_at, updated_at)"
            f" VALUES ('{'f' * 32}', '{'e' * 32}', :platform, 'digital', {stamp})"
        ),
        {"platform": platform_id},
    )


def test_0014_recovers_from_a_run_that_added_the_columns_and_failed(
    alembic_config: Config, engine: Engine
) -> None:
    """Round 4 retest: the first 0014 rebuilt `platforms` and failed on the foreign keys of the
    owner's copies, leaving the two columns added at 0013. A re-run adds them again cleanly."""
    from sqlalchemy import text

    command.upgrade(alembic_config, "0013")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO platforms (id, name, created_at, updated_at)"
                " VALUES (:id, 'Steam', '2026-01-01', '2026-01-01')"
            ),
            {"id": "a" * 32},
        )
        _owned_copy(connection, "a" * 32)
        connection.execute(text("ALTER TABLE platforms ADD COLUMN media JSON"))
        connection.execute(text("ALTER TABLE platforms ADD COLUMN format VARCHAR(8)"))

    command.upgrade(alembic_config, "head")
    with engine.connect() as connection:
        media = connection.execute(
            text("SELECT media FROM platforms WHERE name = 'Steam'")
        ).scalar_one()
        copies = connection.execute(text("SELECT count(*) FROM copies")).scalar_one()
    assert media in ('["game"]', ["game"])
    assert copies == 1
    engine.dispose()


# Seeded formats a later migration adds (0021, beta round K.25), not 0014.
SEEDED_AFTER_0014 = {"Digital (music files)"}


def test_0021_adds_the_album_digital_format_once_and_down_removes_it(
    alembic_config: Config, engine: Engine
) -> None:
    """Beta round (K.25): a new database gets "Digital (music files)" like the other album
    formats; one the RYM import already gave it keeps its own row (no duplicate)."""
    from sqlalchemy import text

    query = text("SELECT media, format, kind FROM platforms WHERE name = 'Digital (music files)'")
    command.upgrade(alembic_config, "0021")
    with engine.connect() as connection:
        rows = connection.execute(query).all()
    assert [(r.format, r.kind) for r in rows] == [("digital", "format")]
    assert "album" in str(rows[0].media)

    command.downgrade(alembic_config, "0020")
    with engine.connect() as connection:
        assert connection.execute(query).all() == []
    command.upgrade(alembic_config, "0021")  # the importer's row existed: still one row
    command.downgrade(alembic_config, "0020")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO platforms (id, name, media, format, kind, drm_free, created_at,"
                " updated_at) VALUES (:id, 'Digital (music files)', '[\"album\"]', 'digital',"
                " 'format', 0, '2026-01-01', '2026-01-01')"
            ),
            {"id": "c" * 32},
        )
    command.upgrade(alembic_config, "0021")
    with engine.connect() as connection:
        assert len(connection.execute(query).all()) == 1
    engine.dispose()


def test_0014_marks_old_platforms_as_games_and_adds_the_other_formats(
    alembic_config: Config, engine: Engine
) -> None:
    """Round 4 (S26 note 4): an old platform becomes a game one; the seeded formats arrive
    with their media and format, the same as `platforms.toml`; down undoes it."""
    import json

    from sqlalchemy import text

    from mediary.library.enums import PlatformKind
    from mediary.library.seed import default_platforms

    command.upgrade(alembic_config, "0013")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO platforms (id, name, created_at, updated_at)"
                " VALUES (:id, :name, '2026-01-01', '2026-01-01')"
            ),
            [{"id": "a" * 32, "name": "Steam"}, {"id": "b" * 32, "name": "DVD"}],
        )
        _owned_copy(connection, "a" * 32)  # a COPY points at Steam (the real database's case)

    command.upgrade(alembic_config, "0014")
    with engine.connect() as connection:
        rows = {
            name: (json.loads(media) if isinstance(media, str) else media, fmt)
            for name, media, fmt in connection.execute(
                text("SELECT name, media, format FROM platforms")
            )
        }
    assert rows["Steam"] == (["game"], None)
    assert rows["DVD"] == (["game"], None)  # it existed: left as a game platform, not doubled
    for seeded in default_platforms():
        if seeded.kind is PlatformKind.FORMAT and seeded.name not in {"DVD", *SEEDED_AFTER_0014}:
            media = [m.value for m in seeded.media]
            fmt = None if seeded.format is None else seeded.format.value
            assert rows[seeded.name] == (media, fmt), seeded.name

    command.downgrade(alembic_config, "0013")
    with engine.connect() as connection:
        names = set(connection.execute(text("SELECT name FROM platforms")).scalars())
    assert names == {"Steam", "DVD"}
    engine.dispose()


def test_0015_turns_want_values_into_lines_and_back(
    alembic_config: Config, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    """Stage 31: each old WANT value becomes lines on "Any platform" (either = two, no =
    none); Steam becomes a store; down rebuilds the values, nothing lost (acceptance 2)."""
    import logging

    from sqlalchemy import text

    command.upgrade(alembic_config, "0014")
    stamp = "'2026-01-01', '2026-01-01'"
    wants = {"physical": "1", "digital": "2", "either": "3", "no": "4"}
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO platforms (id, name, media, created_at, updated_at)"
                f" VALUES (:id, 'Steam', '[\"game\"]', {stamp})"
            ),
            {"id": "a" * 32},
        )
        _owned_copy(connection, "a" * 32)
        for want, digit in wants.items():
            connection.execute(
                text(
                    "INSERT INTO works (id, medium, original_title, release_precision, details,"
                    f" created_at, updated_at) VALUES (:id, 'game', :title, 'unknown', '{{}}',"
                    f" {stamp})"
                ),
                {"id": digit * 32, "title": want},
            )
            connection.execute(
                text(
                    "INSERT INTO entries (id, work_id, want, custom_fields, created_at,"
                    f" updated_at) VALUES (:id, :work, :want, '{{}}', {stamp})"
                ),
                {"id": "c" + digit * 31, "work": digit * 32, "want": want},
            )

    with caplog.at_level(logging.INFO, logger="alembic.runtime.migration"):
        command.upgrade(alembic_config, "0015")
    assert "3 WANT values became 4 want lines" in caplog.text
    with engine.connect() as connection:
        lines = sorted(
            connection.execute(
                text(
                    "SELECT w.original_title, p.name, l.format FROM want_lines l"
                    " JOIN entries e ON e.id = l.entry_id JOIN works w ON w.id = e.work_id"
                    " JOIN platforms p ON p.id = l.platform_id"
                )
            ).all()
        )
        kinds = dict(connection.execute(text("SELECT name, kind FROM platforms")).all())
        steam = connection.execute(
            text("SELECT format, drm_free FROM platforms WHERE name = 'Steam'")
        ).one()
        gog = connection.execute(text("SELECT drm_free FROM platforms WHERE name = 'GOG'")).one()
        columns = {c["name"] for c in inspect(connection).get_columns("entries")}
    assert lines == [
        ("digital", "Any platform", "digital"),
        ("either", "Any platform", "digital"),
        ("either", "Any platform", "physical"),
        ("physical", "Any platform", "physical"),
    ]
    assert kinds["Steam"] == "store"
    assert kinds["Any platform"] == "platform"
    assert kinds["Blu-ray"] == "format"
    assert tuple(steam) == ("digital", 0)
    assert tuple(gog) == (1,)
    assert "want" not in columns

    command.downgrade(alembic_config, "0014")
    with engine.connect() as connection:
        restored = dict(
            connection.execute(
                text(
                    "SELECT w.original_title, e.want FROM entries e"
                    " JOIN works w ON w.id = e.work_id WHERE w.original_title != 'Hades'"
                )
            ).all()
        )
        names = set(connection.execute(text("SELECT name FROM platforms")).scalars())
    assert restored == {want: want for want in wants}
    assert "Steam" in names  # a COPY uses it
    assert not names & {"Any platform", "GOG", "Epic Games Store"}

    command.upgrade(alembic_config, "0015")  # and up again
    with engine.connect() as connection:
        count = connection.execute(text("SELECT count(*) FROM want_lines")).scalar_one()
    assert count == 4
    engine.dispose()


def test_0016_platforms_imply_formats_and_either_lines(
    alembic_config: Config, engine: Engine
) -> None:
    """23/12/2026: every platform implies a format; copies and want lines take it; "Any
    platform" becomes the format-less "Either" (kind any); doubled lines fold; down puts the
    two-line "either" back."""
    from sqlalchemy import text

    command.upgrade(alembic_config, "0014")
    stamp = "'2026-01-01', '2026-01-01'"
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO platforms (id, name, media, created_at, updated_at)"
                f" VALUES (:id, :name, '[\"game\"]', {stamp})"
            ),
            [{"id": "a" * 32, "name": "3DS"}, {"id": "b" * 32, "name": "PS5"}],
        )
        _owned_copy(connection, "a" * 32)  # a digital copy on the 3DS
    command.upgrade(alembic_config, "0015")
    with engine.begin() as connection:
        any_id = connection.execute(
            text("SELECT id FROM platforms WHERE name = 'Any platform'")
        ).scalar_one()
        for number, (platform, fmt) in enumerate(
            [
                ("a" * 32, "physical"),
                ("a" * 32, "digital"),
                (any_id, "physical"),
                (any_id, "digital"),
            ]
        ):
            connection.execute(
                text(
                    "INSERT INTO want_lines (id, entry_id, platform_id, format, created_at,"
                    f" updated_at) VALUES (:id, :entry, :platform, :fmt, {stamp})"
                ),
                {"id": str(number) * 32, "entry": "e" * 32, "platform": platform, "fmt": fmt},
            )

    command.upgrade(alembic_config, "0016")
    with engine.connect() as connection:
        rows = dict(connection.execute(text("SELECT name, format FROM platforms")).all())
        kinds = dict(connection.execute(text("SELECT name, kind FROM platforms")).all())
        copy_formats = list(connection.execute(text("SELECT format FROM copies")).scalars())
        lines = sorted(
            connection.execute(
                text(
                    "SELECT p.name, l.format FROM want_lines l"
                    " JOIN platforms p ON p.id = l.platform_id"
                )
            ).all(),
            key=str,
        )
    assert rows["3DS"] == "physical"
    assert rows["PS5"] == "physical"  # not seeded, no copies: physical
    assert rows["Steam"] == "digital"
    assert (kinds["Any platform"], rows["Any platform"]) == ("any", None)
    assert copy_formats == ["physical"]  # the 3DS decides
    assert lines == [("3DS", "physical"), ("Any platform", None)]

    command.downgrade(alembic_config, "0015")
    with engine.connect() as connection:
        rows = dict(connection.execute(text("SELECT name, format FROM platforms")).all())
        kind = connection.execute(
            text("SELECT kind FROM platforms WHERE name = 'Any platform'")
        ).scalar_one()
        either = sorted(
            connection.execute(
                text("SELECT format FROM want_lines WHERE platform_id = :id"), {"id": any_id}
            ).scalars()
        )
    assert (rows["3DS"], rows["PS5"], kind) == (None, "physical", "platform")
    assert either == ["digital", "physical"]
    command.upgrade(alembic_config, "head")
    engine.dispose()


def test_0022_keeps_one_favourite_per_entry_and_period(
    alembic_config: Config, engine: Engine
) -> None:
    """Stage 45: duplicates merge into the latest session's row at the lowest position."""
    from sqlalchemy import text

    stamp = "'2026-01-01', '2026-01-01'"
    command.upgrade(alembic_config, "0021")
    with engine.begin() as connection:
        run = connection.execute
        run(
            text(
                "INSERT INTO periods (id, name, kind, created_at, updated_at)"
                f" VALUES (:id, '2024', 'yearly', {stamp})"
            ),
            {"id": "e" * 32},
        )
        # Entry a: sessions a1 (pos 0) and a2 (pos 2); entry b: b1 (pos 1); c: c1 (pos 3).
        sessions = [("a", 1, 0), ("a", 2, 2), ("b", 1, 1), ("c", 1, 3)]
        for letter in "abc":
            run(
                text(
                    "INSERT INTO works (id, medium, original_title, release_precision, details,"
                    f" created_at, updated_at) VALUES (:id, 'game', :title, 'unknown', '{{}}',"
                    f" {stamp})"
                ),
                {"id": letter * 32, "title": f"Game {letter}"},
            )
            run(
                text(
                    "INSERT INTO entries (id, work_id, custom_fields, hidden_from_friends,"
                    f" created_at, updated_at) VALUES (:id, :id, '{{}}', 0, {stamp})"
                ),
                {"id": letter * 32},
            )
        for letter, sequence, position in sessions:
            session_id = f"{letter}{sequence}".ljust(32, "0")
            run(
                text(
                    "INSERT INTO sessions (id, entry_id, sequence, status, start_precision,"
                    " finish_precision, period_id, unsplit, created_at, updated_at) VALUES"
                    f" (:id, :entry, :seq, 'finished', 'unknown', 'unknown', :period, 0, {stamp})"
                ),
                {"id": session_id, "entry": letter * 32, "seq": sequence, "period": "e" * 32},
            )
            run(
                text(
                    "INSERT INTO hof_period_favourites (id, period_id, medium, session_id,"
                    f" position, created_at, updated_at) VALUES (:id, :period, 'game', :sid,"
                    f" :position, {stamp})"
                ),
                {
                    "id": f"f{letter}{sequence}".ljust(32, "0"),
                    "period": "e" * 32,
                    "sid": session_id,
                    "position": position,
                },
            )

    command.upgrade(alembic_config, "0022")
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT substr(session_id, 1, 2), position FROM hof_period_favourites"
                " ORDER BY position"
            )
        ).all()
    assert [tuple(row) for row in rows] == [("a2", 0), ("b1", 1), ("c1", 2)]
    command.downgrade(alembic_config, "0021")  # data only: nothing to restore
    engine.dispose()


def test_0023_boss_labels_in_english_and_back(alembic_config: Config, engine: Engine) -> None:
    from sqlalchemy import text

    stamp = "'2026-01-01', '2026-01-01'"
    command.upgrade(alembic_config, "0022")
    rows = [("Main", "Główni", "Podstawka"), ("DLC - Optional", "Opcjonalni", "DLC")]
    rows += [("Other", "Poboczni", "Inne")]
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO side_datasets (id, name, rating_min, rating_max, zero_unrated,"
                f" visibility, parameters, created_at, updated_at) VALUES (:id, 'Bosses', 1, 6,"
                f" 1, 'private', '{{}}', {stamp})"
            ),
            {"id": "d" * 32},
        )
        for position, (category, group, source) in enumerate(rows):
            connection.execute(
                text(
                    'INSERT INTO side_dictionary (id, dataset_id, category, "group", source,'
                    f" position, created_at, updated_at) VALUES (:id, :ds, :category, :group,"
                    f" :source, :position, {stamp})"
                ),
                {
                    "id": str(position) * 32,
                    "ds": "d" * 32,
                    "category": category,
                    "group": group,
                    "source": source,
                    "position": position,
                },
            )

    def labels() -> list[tuple[str, str]]:
        with engine.connect() as connection:
            found = connection.execute(
                text('SELECT "group", source FROM side_dictionary ORDER BY position')
            ).all()
        return [(group, source) for group, source in found]

    command.upgrade(alembic_config, "0023")
    assert labels() == [("Main", "Base game"), ("Optional", "DLC"), ("Poboczni", "Inne")]
    command.downgrade(alembic_config, "0022")
    assert labels() == [("Główni", "Podstawka"), ("Opcjonalni", "DLC"), ("Poboczni", "Inne")]
    engine.dispose()
