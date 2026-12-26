"""Steam owned-games import (README §7): ownership and playtime from the Steam Web API.

Every owned game is matched on its Steam app id (a WORK's `steam` external ID):

- **known** → a COPY (Steam, digital) unless the ENTRY already has one on that PLATFORM, and
  the playtime in hours as the latest SESSION's PROGRESS when that is unknown or lower (never
  lowered: hours on other platforms may be in it);
- **unknown** → a new WORK + Backlog ENTRY with that COPY and PROGRESS, flagged in IMPORT
  REVIEW (importer `steam_owned`, source key = the app id). The proposal is the new entry;
  the other candidates are library games without a Steam ID and a similar title. Picking
  one of them (or a manually searched hit whose ID a library game has) merges on the next
  run: the new entry is deleted, while still untouched, and its IDs, COPY and PROGRESS go
  to the picked game. New entries get metadata and a COVER like a QUICK-ADD.

Idempotent: a re-run adds no second COPY and never lowers PROGRESS. An app id whose
imported entry was deleted in the app (its review item remains) is not created again.
"""

import logging
import tomllib
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.config import Settings
from mediary.covers.models import Cover
from mediary.covers.pipeline import CoverPipeline, cover_sources
from mediary.covers.storage import CoverStore
from mediary.imports.library_match import (
    IdIndex,
    LibraryWork,
    chosen_work,
    library_candidate,
    local_work,
    similar_works,
)
from mediary.imports.matching import MatchSettings, load_match_settings, normalise_title
from mediary.imports.report import ImportReport
from mediary.imports.review import ImportReviewItem, ReviewKind, queue_review
from mediary.library import locks, protection, service
from mediary.library.deletions import BLOCKED, Deletions
from mediary.library.enums import CopyFormat, Medium, Status
from mediary.library.models import Copy, Entry, Platform, Work, WorkExternalId
from mediary.library.quick_add import complete_entry
from mediary.library.rules import latest_session, new_entry
from mediary.metadata.games import game_length_source, game_match_sources
from mediary.metadata.http import create_http_client
from mediary.metadata.settings import load_metadata_settings
from mediary.metadata.steam_owned import OwnedGame, SteamOwnedClient
from mediary.security.ids import valid_ids

IMPORTER = "steam_owned"
MEDIUM = Medium.GAME
STEAM = "steam"

log = logging.getLogger(__name__)

type Progress = Callable[[float, str], None]


class SteamImportSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    platform: str
    format: CopyFormat


@cache
def load_steam_import_settings() -> SteamImportSettings:
    path = resources.files("mediary.imports").joinpath("defaults/steam_owned.toml")
    return SteamImportSettings.model_validate(tomllib.loads(path.read_text("utf-8")))


@dataclass(frozen=True)
class NewSteamEntry:
    work_id: uuid.UUID
    entry_id: uuid.UUID
    title: str


@dataclass
class SteamImportResult:
    report: ImportReport
    new_entries: list[NewSteamEntry] = field(default_factory=list)


# --- pure rules ------------------------------------------------------------------------


def playtime_hours(minutes: int) -> float:
    return round(minutes / 60, 1)


def raised_progress(current: float | None, hours: float) -> float | None:
    """The PROGRESS to store, or None to keep it: Steam's hours only when they say more."""
    if hours <= 0 or (current is not None and current >= hours):
        return None
    return hours


def merge_target(
    choice: Mapping[str, Any] | None, id_index: Mapping[tuple[str, str], uuid.UUID], own: uuid.UUID
) -> uuid.UUID | None:
    """The library WORK a review decision says the Steam game is, when not its own WORK."""
    target = chosen_work(choice, id_index)
    return target if target != own else None


def new_entry_candidate(game: OwnedGame, work_id: uuid.UUID) -> dict[str, Any]:
    # The smallest built image is the review thumbnail (the hero is 3840 px wide).
    images = sorted(load_metadata_settings().steam.images, key=lambda image: image.width or 0)
    return {
        "source": STEAM,
        "source_id": game.app_id,
        "title": game.name,
        "polish_title": None,
        "year": None,
        "external_ids": {STEAM: game.app_id},
        "cover_url": images[0].url.format(appid=game.app_id) if images else None,
        "kind": "new entry",
        "score": None,
        "work_id": str(work_id),
    }


def _untouched(entry: Entry) -> bool:
    """Still as the import made it: one unrated Backlog SESSION with no note, no PRIORITY."""
    if len(entry.sessions) != 1 or entry.priority is not None:
        return False
    session = entry.sessions[0]
    return (
        session.status is Status.BACKLOG
        and session.quality is None
        and session.enjoyment is None
        and not session.note
    )


# --- the import ------------------------------------------------------------------------


class _Run:
    """One import inside one database transaction."""

    def __init__(
        self,
        db: Session,
        report: ImportReport,
        settings: SteamImportSettings,
        match_settings: MatchSettings,
    ) -> None:
        self.db = db
        self.report = report
        self.settings = settings
        self.match_settings = match_settings
        self.platform = self._platform(settings.platform)
        self.id_index: IdIndex = {
            (row.source, row.value): row.work_id for row in db.scalars(select(WorkExternalId))
        }
        self.decisions = {
            item.source_key: item
            for item in db.scalars(
                select(ImportReviewItem).where(ImportReviewItem.importer == IMPORTER)
            )
        }
        entries = db.scalars(
            select(Entry)
            .join(Work)
            .where(Work.medium == MEDIUM)
            .options(
                selectinload(Entry.sessions),
                selectinload(Entry.copies),
                selectinload(Entry.work).selectinload(Work.external_ids),
            )
        )
        self.entries: dict[uuid.UUID, Entry] = {entry.work_id: entry for entry in entries}
        self.library = [
            LibraryWork(entry.work_id, local_work(entry.work))
            for entry in self.entries.values()
            if STEAM not in {external.source for external in entry.work.external_ids}
        ]
        self.new_entries: list[NewSteamEntry] = []
        self.with_cover = set(db.scalars(select(Cover.entry_id)))
        # PROTECTED entries and DELETED ENTRIES (stage 48, ADR-0023).
        self.defaults = protection.load_defaults(db)
        self.deleted = Deletions.load(db)

    def _protected(self, entry: Entry) -> bool:
        if protection.is_protected(entry, self.defaults):
            self.report.count(protection.SKIPPED)
            return True
        return False

    def _unfinished(self, entry: Entry, decision: ImportReviewItem | None) -> bool:
        """A WORK an earlier run created and never completed (it stopped halfway, K.8): still
        only its Steam ID, and no metadata or no COVER yet."""
        work = entry.work
        created_by_steam = decision is not None and decision.payload.get("work_id") == str(work.id)
        steam_only = {external.source for external in work.external_ids} == {STEAM}
        no_metadata = not work.details and work.release_date is None
        # Any cover row counts: a cover cleared to the TITLE TILE by hand is not fetched again.
        no_cover = entry.id not in self.with_cover
        return created_by_steam and steam_only and (no_metadata or no_cover)

    def _platform(self, name: str) -> Platform:
        platform = self.db.scalar(select(Platform).where(Platform.name == name))
        if platform is None:
            platform = Platform(name=name, media=[Medium.GAME.value])
            self.db.add(platform)
            self.db.flush()
            self.report.count(f"platform {name} added")
        return platform

    def game(self, game: OwnedGame) -> None:
        report = self.report
        work_id = self.id_index.get((STEAM, game.app_id))
        decision = self.decisions.get(game.app_id)
        if work_id is not None and decision is not None:
            target = merge_target(decision.choice, self.id_index, work_id)
            if target is not None:
                work_id = self._merge(game, decision, work_id, target)
        if work_id is None:
            if decision is not None:
                report.skipped += 1
                report.count("deleted in the app, not re-created")
                return
            if self.deleted.blocked(ids={STEAM: game.app_id}):
                report.skipped += 1
                report.count(BLOCKED)
                return
            joined = self._join_same_title(game)
            if joined is not None:
                if joined:
                    report.updated += 1
                else:
                    report.skipped += 1
                return
            self._create(game)
            report.created += 1
            return
        entry = self.entries.get(work_id)
        if entry is None:
            report.skipped += 1
            report.warn(f"{game.name!r}: Steam app {game.app_id} belongs to a non-game work")
            return
        if self._protected(entry):
            report.skipped += 1
            return
        if self._unfinished(entry, decision):
            self.new_entries.append(NewSteamEntry(work_id, entry.id, game.name))
            report.count("unfinished entries to complete")
        if self._apply(entry, game):
            report.updated += 1
        else:
            report.skipped += 1

    def _join_same_title(self, game: OwnedGame) -> bool | None:
        """An unknown app id joins the one library game (no Steam ID yet) with the same
        normalised title: Steam ID, COPY and playtime, no new entry (stage 46, ADR-0021).
        No such game, or several, and the usual new entry + review follows (None). A PROTECTED
        same-title game (stage 48) is left as it is and no duplicate is made (False)."""
        key = normalise_title(game.name)
        same = [work for work in self.library if key and key in work.local.keys]
        if len(same) != 1:
            return None
        entry = self.entries[same[0].id]
        if self._protected(entry):
            return False
        if not locks.may_add_id(entry.work, STEAM):
            return None
        ids = valid_ids({STEAM: game.app_id}, self.report.warn)
        if not ids:
            return None
        entry.work.external_ids.append(WorkExternalId(source=STEAM, value=game.app_id))
        self.id_index[(STEAM, game.app_id)] = entry.work_id
        self.library = [work for work in self.library if work.id != entry.work_id]
        self._apply(entry, game)
        self.db.flush()
        self.report.count("matched to a library game by title")
        return True

    def _apply(self, entry: Entry, game: OwnedGame) -> bool:
        changed = False
        if not any(copy.platform_id == self.platform.id for copy in entry.copies):
            entry.copies.append(
                Copy(platform=self.platform, format=self.platform.format or self.settings.format)
            )
            self.report.count("copies added")
            changed = True
        session = latest_session(entry.sessions)
        progress = raised_progress(session.progress, playtime_hours(game.playtime_minutes))
        if progress is not None:
            session.progress = progress
            self.report.count("playtime updated")
            changed = True
        return changed

    def _create(self, game: OwnedGame) -> None:
        ids = valid_ids({STEAM: game.app_id}, self.report.warn)
        work = Work(
            medium=MEDIUM,
            original_title=game.name,
            external_ids=[WorkExternalId(source=s, value=v) for s, v in ids.items()],
        )
        entry = new_entry(work)
        self.db.add(entry)
        self._apply(entry, game)
        self.db.flush()
        self.entries[work.id] = entry
        self.id_index[(STEAM, game.app_id)] = work.id
        similar = similar_works(game.name, self.library, self.match_settings)
        queue_review(
            self.db,
            importer=IMPORTER,
            kind=ReviewKind.MATCH,
            source_key=game.app_id,
            title=game.name,
            payload={
                "app_id": game.app_id,
                "title": game.name,
                "playtime_hours": playtime_hours(game.playtime_minutes),
                "work_id": str(work.id),
                "entry_id": str(entry.id),
            },
            candidates=[
                new_entry_candidate(game, work.id),
                *(library_candidate(score, other) for score, other in similar),
            ],
        )
        self.new_entries.append(NewSteamEntry(work.id, entry.id, game.name))
        if similar:
            self.report.count("new entries with a similar library game")

    def _merge(
        self, game: OwnedGame, decision: ImportReviewItem, own: uuid.UUID, target_id: uuid.UUID
    ) -> uuid.UUID:
        """Fold the entry an earlier run created into the picked library game."""
        imported = self.entries.get(own)
        target = self.entries.get(target_id)
        if target is None:
            self.report.warn(f"{game.name!r}: the game picked in review is not in the library")
            return own
        if protection.is_protected(target, self.defaults) or (
            imported is not None and protection.is_protected(imported, self.defaults)
        ):
            self.report.warn(
                f"{game.name!r}: a protected entry would change; unprotect it to merge"
            )
            return own
        if any(external.source == STEAM for external in target.work.external_ids):
            self.report.warn(
                f"{game.name!r}: the game picked in review already has another Steam ID"
            )
            return own
        if not locks.may_add_id(target.work, STEAM):
            self.report.warn(
                f"{game.name!r}: the Steam ID of the game picked in review was edited by hand; "
                "merge it by hand"
            )
            return own
        if (
            imported is None
            or str(imported.id) != decision.payload.get("entry_id")
            or not _untouched(imported)
        ):
            self.report.warn(
                f"{game.name!r}: the entry an earlier Steam import created was changed since; "
                "merge it into the picked game by hand"
            )
            return own
        moved = [(external.source, external.value) for external in imported.work.external_ids]
        service.delete_entry(self.db, imported)
        del self.entries[own]
        for source, value in moved:
            self.id_index.pop((source, value), None)
            if locks.may_add_id(target.work, source):
                target.work.external_ids.append(WorkExternalId(source=source, value=value))
                self.id_index[(source, value)] = target_id
        self.db.flush()
        self.library = [work for work in self.library if work.id != target_id]
        self.report.count("merged into a library game")
        return target_id


def run_import(
    sessions: sessionmaker[Session],
    games: Sequence[OwnedGame],
    *,
    dry_run: bool = False,
    settings: SteamImportSettings | None = None,
    match_settings: MatchSettings | None = None,
) -> SteamImportResult:
    """Apply the owned games in one transaction (rolled back on a dry run)."""
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    with sessions() as db:
        run = _Run(
            db,
            report,
            settings or load_steam_import_settings(),
            match_settings or load_match_settings(),
        )
        seen: set[str] = set()
        for game in games:
            if game.app_id in seen:
                continue
            seen.add(game.app_id)
            report.read += 1
            run.game(game)
        if dry_run:
            db.rollback()
            return SteamImportResult(report)
        db.commit()
    return SteamImportResult(report, run.new_entries)


type Complete = Callable[[NewSteamEntry], Mapping[str, Any]]


def complete_new_entries(
    result: SteamImportResult, complete: Complete, progress: Progress | None = None
) -> None:
    """Metadata and a COVER for each new entry (`complete` = QUICK-ADD's background part).
    A failure is a warning; the entry stays as imported."""
    report = result.report
    total = len(result.new_entries)
    for number, new in enumerate(result.new_entries):
        if progress is not None:
            progress(0.1 + 0.9 * number / total, new.title)
        try:
            outcome = complete(new)
        except Exception as error:  # one bad entry must not stop the others
            log.exception("completing %s failed", new.title)
            report.warn(f"{new.title!r}: metadata / cover failed: {error}")
            continue
        report.count("new entries completed")
        if (outcome.get("cover") or {}).get("status") == "fetched":
            report.count("covers fetched")


def run_steam_import(
    sessions: sessionmaker[Session],
    settings: Settings,
    *,
    dry_run: bool = False,
    progress: Progress | None = None,
) -> ImportReport:
    """Fetch the owned games, import them, then complete the new entries. Raises
    `SourceError` when Steam can't be asked (no key / SteamID64, private profile, HTTP)."""
    with create_http_client(settings.data_dir) as http:
        if progress is not None:
            progress(0.0, "owned games")
        client = SteamOwnedClient(http, settings.keys.steam, settings.accounts.steam_id)
        result = run_import(sessions, client.owned_games(), dry_run=dry_run)
        if result.new_entries:
            pipeline = CoverPipeline(
                sessions,
                CoverStore.for_data_dir(settings.data_dir),
                http,
                cover_sources(http, settings.keys),
            )
            sources = game_match_sources(http, settings.keys)
            length_source = game_length_source(http)

            def complete(new: NewSteamEntry) -> Mapping[str, Any]:
                return complete_entry(
                    sessions, sources, length_source, pipeline, new.work_id, new.entry_id, new=True
                )

            complete_new_entries(result, complete, progress)
    if progress is not None:
        progress(1.0, "done")
    return result.report
