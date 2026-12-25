"""RYM import (README §7 backfill): RateYourMusic's `/musicexport` CSV into the album library.
Mediary never contacts RYM.

Each row is keyed on its RYM album id (IMPORT LINK) and found or created by
`rated_rows.LibraryRows` on artist + title + year (a library album whose artists are known
must share one; a new album is searched on MusicBrainz as "artist title", and its hit must
name the artist too, then completed like a QUICK-ADD). A rating lands on the album's latest
rated SESSION (else its latest played one, else a new listen, undated): an IMPORTED SCORE
on the file's scale (`rym.toml`, 1-10 on the real export) and both ratings (UNSPLIT) by the
rules of `imports.ratings`, so a different UNSPLIT rating becomes a CONFLICT in IMPORT REVIEW.
Ownership "owned" adds a COPY and "wanted" a WANT line on the Media Type's PLATFORM ("Either"
for a want without one). A review fills an empty THOUGHTS NOTE (Private). Re-runs add
nothing twice.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.imports.matching import MatchSettings, load_match_settings
from mediary.imports.rated_rows import (
    LibraryRows,
    NewEntry,
    Progress,
    RowWork,
    claim_session,
    complete_with_sources,
    played_session,
    search_new_works,
)
from mediary.imports.ratings import (
    ScoredRow,
    ScoreSource,
    apply_rating,
    set_imported_score,
    to_rating,
)
from mediary.imports.report import ImportReport, reconcile_favourites
from mediary.imports.review import ReviewKind
from mediary.imports.rym.reader import (
    MediaType,
    Ownership,
    RymFile,
    RymRow,
    RymSettings,
    Scale,
    load_rym_settings,
    read_csv,
)
from mediary.library.enums import CopyFormat, Medium, PlatformKind
from mediary.library.models import Copy, Entry, EntrySession, Platform, WantLine

IMPORTER = "rym"
MEDIUM = Medium.ALBUM


def score_source(scale: Scale, settings: RymSettings | None = None) -> ScoreSource:
    settings = settings or load_rym_settings()
    return ScoreSource(IMPORTER, settings.label, scale.low, scale.high, settings.zero_unrated)


def row_work(row: RymRow) -> RowWork:
    return RowWork(key=row.key, title=row.title, year=row.year, creator=row.artist)


class _Platforms:
    """The album PLATFORMS ownership rows point at, by name; a missing one is added."""

    def __init__(self, db: Session, report: ImportReport) -> None:
        self.db = db
        self.report = report
        self.by_name: dict[str, Platform | None] = {}

    def either(self) -> Platform | None:
        if "" not in self.by_name:
            self.by_name[""] = self.db.scalar(
                select(Platform).where(Platform.kind == PlatformKind.ANY)
            )
            if self.by_name[""] is None:
                self.report.warn('no "Any platform" PLATFORM: wants without a Media Type skipped')
        return self.by_name[""]

    def of(self, media: MediaType) -> Platform | None:
        if media.platform in self.by_name:
            return self.by_name[media.platform]
        platform = self.db.scalar(select(Platform).where(Platform.name == media.platform))
        if platform is None:
            platform = Platform(
                name=media.platform,
                media=[MEDIUM.value],
                format=CopyFormat(media.format),
                kind=PlatformKind.FORMAT,
            )
            self.db.add(platform)
            self.db.flush()
            self.report.count(f"platform {media.platform} added")
        elif (
            not platform.fits(MEDIUM)
            or platform.format is None
            or platform.kind in (PlatformKind.HARDWARE, PlatformKind.ANY)
        ):
            self.report.warn(
                f"PLATFORM {platform.name!r} is not an album format with a physical / digital "
                "format: its copies and wants were skipped (fix it in Settings → Platforms)"
            )
            platform = None
        self.by_name[media.platform] = platform
        return platform


class _Run:
    def __init__(self, rows: LibraryRows, scale: Scale, settings: RymSettings) -> None:
        self.rows = rows
        self.report = rows.report
        self.settings = settings
        self.source = score_source(scale, settings)
        self.platforms = _Platforms(rows.db, rows.report)
        self.unknown_media: set[str] = set()

    def row(self, row: RymRow) -> None:
        rows, report = self.rows, self.report
        rating = None if row.rating is None else to_rating(row.rating, self.source)
        if rating is None and row.ownership is None and not row.review:
            report.skipped += 1
            report.count("not rated, owned or wanted")
            return
        entry = rows.find_entry(row_work(row), [row.key])
        if entry is None:
            report.skipped += 1
            return
        session = rows.links.get(row.key)
        created = session is None
        if session is None:
            session = self._session(entry, rated=rating is not None)
            rows.link(row.key, session)
        changed = False
        if row.rating is not None and rating is not None:
            changed |= rows.mark_finished(session, None)
            changed |= set_imported_score(session, self.source, row.rating, None)
            scored = ScoredRow(
                key=row.key,
                title=row.title,
                value=row.rating,
                rating=rating,
                payload={"site": self.source.label, "site_id": row.key, "title": row.title},
            )
            decision = rows.decision(ReviewKind.CONFLICT, row.key)
            changed |= apply_rating(rows.db, session, self.source, scored, decision, report)
        changed |= rows.set_note(session, row.review)
        changed |= self._ownership(entry, row)
        if created:
            report.created += 1
        elif changed:
            report.updated += 1
        else:
            report.skipped += 1

    def _session(self, entry: Entry, *, rated: bool) -> EntrySession:
        """A rated row: the listen the rating belongs to (as Filmweb's). Otherwise (a want or
        a review only) a blank Backlog SESSION, else the latest one."""
        rows = self.rows
        if rated:
            return (
                played_session(entry, rows.claimed)
                or claim_session(entry, rows.claimed, None)
                or rows.new_session(entry)
            )
        blank = claim_session(entry, rows.claimed, None)
        return blank or max(entry.sessions, key=lambda s: s.sequence)

    def _ownership(self, entry: Entry, row: RymRow) -> bool:
        if row.ownership is None:
            return False
        media = self.settings.media_type(row.media_type) if row.media_type else None
        if row.media_type and media is None:
            self.unknown_media.add(row.media_type)
        if row.ownership is Ownership.OWNED:
            if media is None:
                self.report.count("owned, no known Media Type (no copy added)")
                return False
            platform = self.platforms.of(media)
            if platform is None or platform.format is None:
                return False
            if any(copy.platform_id == platform.id for copy in entry.copies):
                return False
            entry.copies.append(Copy(platform=platform, format=platform.format))
            self.report.count("copies added")
            return True
        platform = self.platforms.of(media) if media else self.platforms.either()
        if platform is None:
            return False
        if any(line.platform_id == platform.id for line in entry.want_lines) or any(
            copy.platform_id == platform.id for copy in entry.copies
        ):
            return False
        entry.want_lines.append(WantLine(platform=platform, format=platform.format))
        self.report.count("want lines added")
        return True

    def finish(self) -> None:
        if self.unknown_media:
            self.report.warn(
                "unknown Media Types (no PLATFORM; add them to rym.toml): "
                + ", ".join(sorted(self.unknown_media))
            )


def run_import(
    sessions: sessionmaker[Session],
    parsed: RymFile,
    *,
    dry_run: bool = False,
    match_settings: MatchSettings | None = None,
    found: Mapping[str, Mapping[str, str]] | None = None,
    settings: RymSettings | None = None,
) -> tuple[ImportReport, list[NewEntry]]:
    """Apply the rows in one transaction (rolled back on a dry run). Returns the report and
    the entries created (none on a dry run), to complete with metadata and a COVER."""
    settings = settings or load_rym_settings()
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    report.counts[f"rating scale {parsed.scale.label}"] = 1
    for warning in parsed.warnings:
        report.warn(warning)
    with sessions() as db:
        rows = LibraryRows(
            db, IMPORTER, MEDIUM, report, match_settings or load_match_settings(), found
        )
        run = _Run(rows, parsed.scale, settings)
        for album in parsed.rows:
            report.read += 1
            run.row(album)
        run.finish()
        reconcile_favourites(db, report)
        if dry_run:
            db.rollback()
            return report, []
        db.commit()
    return report, rows.new_entries


def run_rym_import(
    sessions: sessionmaker[Session],
    settings: Settings,
    path: Path,
    *,
    dry_run: bool = False,
    progress: Progress | None = None,
) -> ImportReport:
    """Read the CSV at `path`, import it, then complete the new albums (MusicBrainz metadata
    and a Cover Art Archive cover). Raises `RymError` when it can't be read."""
    parsed = read_csv(path)
    if progress is not None:
        progress(0.0, f"{len(parsed.rows)} albums")
    keyed: Sequence[tuple[RowWork, Sequence[str]]] = [
        (row_work(row), [row.key]) for row in parsed.rows if _importable(row)
    ]
    # A dry run stays offline: albums not in the library are not searched.
    found = (
        {} if dry_run else search_new_works(sessions, settings, IMPORTER, MEDIUM, keyed, progress)
    )
    report, new_entries = run_import(sessions, parsed, dry_run=dry_run, found=found)
    complete_with_sources(sessions, settings, MEDIUM, report, new_entries, progress)
    if progress is not None:
        progress(1.0, "done")
    return report


def _importable(row: RymRow) -> bool:
    """A row the run will place in the library (others are skipped, so never searched)."""
    return row.rating is not None or row.ownership is not None or bool(row.review)
