"""The `mediary` console script."""

import argparse
import io
import sys
from pathlib import Path

import uvicorn

from mediary.app import create_app
from mediary.config import ApiKeys, load_settings
from mediary.covers.pipeline import open_pipeline
from mediary.covers.service import entries_with_current_source, prune_cover_files
from mediary.covers.storage import CoverStore
from mediary.db import (
    NotMigratedError,
    create_db_engine,
    database_url,
    require_migrated,
    session_factory,
)
from mediary.export import BackupCorruptError, backup_database
from mediary.export.backups import backups_dir
from mediary.imports import (
    enrichment,
    filmweb,
    generic_csv,
    letterboxd,
    rym,
    saved_pages,
    side_dataset,
    spreadsheet,
    steam_owned,
)
from mediary.imports.report import ImportReport
from mediary.imports.spreadsheet.shopping import run_shopping_import
from mediary.library.enums import Medium
from mediary.library.seed import seed_periods, seed_platforms
from mediary.metadata.games import game_sources
from mediary.metadata.http import HttpClient, create_http_client
from mediary.metadata.registry import SOURCE_MEDIA, all_sources
from mediary.metadata.types import MetadataSource, SourceError, WorkCandidate
from mediary.security.guard import ListenError, check_listen_host
from mediary.views.service import seed_policies

# The MEDIA with SOURCES (`mediary.metadata.registry`), in the enum's order.
MEDIA_WITH_SOURCES = [medium.value for medium in Medium if medium in SOURCE_MEDIA]


def _serve(_: argparse.Namespace) -> None:
    settings = load_settings()
    try:
        warning = check_listen_host(settings)
    except ListenError as error:
        sys.exit(str(error))
    if warning:
        print(warning, file=sys.stderr, flush=True)
    try:
        backup = backup_database(settings.data_dir, settings.backups.keep)
    except BackupCorruptError as error:
        print(f"WARNING: {error}", file=sys.stderr, flush=True)
        backup = None
    if backup:
        folder = backups_dir(settings.data_dir)
        print(
            f"Backup: {folder / backup.name} (keeping the last {settings.backups.keep})", flush=True
        )
    uvicorn.run(create_app(settings), host=settings.server.host, port=settings.server.port)


def _seed(_: argparse.Namespace) -> None:
    engine = create_db_engine(database_url(load_settings().data_dir))
    try:
        with session_factory(engine).begin() as db:
            added = seed_platforms(db)
            policies = seed_policies(db)
            periods = seed_periods(db)
    finally:
        engine.dispose()
    print(f"Platforms added: {', '.join(added) if added else 'none (already seeded)'}")
    print(f"Sort policies added: {', '.join(policies) if policies else 'none (already seeded)'}")
    print(f"Periods added or updated: {', '.join(periods) if periods else 'none (up to date)'}")


def _print_report(report: ImportReport) -> None:
    print(report.summary())
    for name, count in report.counts.items():
        print(f"  {name}: {count}")
    for over_cap in report.over_cap:
        print(f"  OVER CAP: {over_cap.list_name} has {over_cap.count} (cap {over_cap.cap})")
    for warning in report.warnings:
        print(f"  warning: {warning}")


def _import_spreadsheet(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))
    covers = CoverStore.for_data_dir(settings.data_dir) if args.covers else None
    try:
        require_migrated(engine)
        report = spreadsheet.run_import(
            session_factory(engine), Path(args.path), dry_run=args.dry_run, covers=covers
        )
    except (NotMigratedError, spreadsheet.SpreadsheetError) as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    _print_report(report)


def _import_shopping(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))
    try:
        require_migrated(engine)
        report = run_shopping_import(session_factory(engine), Path(args.path), dry_run=args.dry_run)
    except (NotMigratedError, spreadsheet.SpreadsheetError) as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    _print_report(report)


def _import_bosses(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))
    try:
        require_migrated(engine)
        result = side_dataset.run_import(
            session_factory(engine), Path(args.path), dry_run=args.dry_run
        )
    except (NotMigratedError, spreadsheet.SpreadsheetError) as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    _print_report(result.report)
    if result.dataset_id is not None:
        print(f"  dataset id: {result.dataset_id}")
    for change in result.changes:
        print(
            f"  change: {change.subject} / {change.item}: "
            f"{change.field} {change.old!r} → {change.new!r}"
        )
    if result.changes:
        print("  (not applied: confirm them in the app or via POST .../import-changes)")


def _import_steam(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))

    def progress(share: float, title: str) -> None:
        print(f"[{share:4.0%}] {title}", flush=True)

    try:
        require_migrated(engine)
        report = steam_owned.run_steam_import(
            session_factory(engine),
            settings,
            dry_run=args.dry_run,
            progress=progress if args.verbose else None,
        )
    except (NotMigratedError, SourceError) as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    _print_report(report)


def _import_saved_pages(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))
    try:
        require_migrated(engine)
        report = saved_pages.run_saved_pages_import(
            session_factory(engine), args.site, Path(args.path), dry_run=args.dry_run
        )
    except (NotMigratedError, saved_pages.SavedPagesError) as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    _print_report(report)
    for row in report.unmatched:
        print(f"  to review: {row.title} ({row.reason})")


def _import_films(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))
    run = {
        "letterboxd": letterboxd.run_letterboxd_import,
        "filmweb": filmweb.run_filmweb_import,
        "rym": rym.run_rym_import,
    }[args.importer]

    def progress(share: float, title: str) -> None:
        print(f"[{share:4.0%}] {title}", flush=True)

    try:
        require_migrated(engine)
        report = run(
            session_factory(engine),
            settings,
            Path(args.path),
            dry_run=args.dry_run,
            progress=progress if args.verbose else None,
        )
    except (
        NotMigratedError,
        letterboxd.LetterboxdError,
        filmweb.FilmwebError,
        rym.RymError,
    ) as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    _print_report(report)
    for row in report.unmatched:
        print(f"  to review: {row.title} ({row.reason})")


def _import_csv(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))

    def progress(share: float, title: str) -> None:
        print(f"[{share:4.0%}] {title}", flush=True)

    try:
        require_migrated(engine)
        report = generic_csv.run_csv_import(
            session_factory(engine),
            settings,
            Path(args.path),
            file_id=args.file_id,
            scale=args.scale,
            dry_run=args.dry_run,
            progress=progress if args.verbose else None,
        )
    except (NotMigratedError, generic_csv.GenericCsvError) as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    _print_report(report)
    for row in report.unmatched:
        print(f"  unmatched: {row.title} ({row.reason})")


def _enrich(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))

    def progress(share: float, title: str) -> None:
        print(f"[{share:4.0%}] {title}", flush=True)

    try:
        require_migrated(engine)
        runner = enrichment.enrichment_runner(Medium(args.medium))
        report = runner(
            session_factory(engine),
            settings,
            limit=args.limit,
            progress=progress if args.verbose else None,
        )
    except NotMigratedError as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    _print_report(report)
    for row in report.unmatched:
        print(f"  unmatched: {row.title} ({row.reason})")


def _covers_refetch(args: argparse.Namespace) -> None:
    """Re-fetch the covers whose current image came from one SOURCE (e.g. RAWG's in-game
    shots, stage 46); hand-cropped covers are left alone, and a cover is only replaced by an
    image from another SOURCE."""
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))
    medium = Medium(args.medium) if args.medium else None
    counts: dict[str, int] = {}
    try:
        require_migrated(engine)
        sessions = session_factory(engine)
        with sessions() as db:
            targets = entries_with_current_source(db, args.current_source, medium)
        print(f"covers from {args.current_source}: {len(targets)}")
        if args.dry_run:
            for _, title in targets:
                print(f"  {title}")
            return
        with open_pipeline(sessions, settings) as pipeline:
            for number, (entry_id, title) in enumerate(targets, 1):
                outcome = pipeline.replace_source(entry_id, args.current_source)
                counts[outcome] = counts.get(outcome, 0) + 1
                if args.verbose:
                    print(f"  {number}/{len(targets)} {title}: {outcome}")
    except NotMigratedError as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    for outcome, number in sorted(counts.items()):
        print(f"  {outcome}: {number}")


def _covers_prune(args: argparse.Namespace) -> None:
    settings = load_settings()
    engine = create_db_engine(database_url(settings.data_dir))
    store = CoverStore.for_data_dir(settings.data_dir)
    try:
        require_migrated(engine)
        with session_factory(engine).begin() as db:
            unused = prune_cover_files(db, store, dry_run=args.dry_run)
    except NotMigratedError as error:
        sys.exit(f"error: {error}")
    finally:
        engine.dispose()
    size = sum(path.stat().st_size for path in unused if path.exists()) if args.dry_run else None
    verb = "would delete" if args.dry_run else "deleted"
    print(f"cover files no cover uses: {verb} {len(unused)}", end="")
    print(f" ({size / 1_000_000:.1f} MB)" if size is not None else "")
    if args.verbose:
        for path in unused:
            print(f"  {path.relative_to(store.root)}")


def _describe(candidate: WorkCandidate) -> str:
    year = candidate.year or "?"
    ids = ", ".join(f"{name}={value}" for name, value in candidate.external_ids.items())
    parts = [f"{candidate.title} ({year})", ids]
    if candidate.polish_title:
        parts.append(f"pl: {candidate.polish_title}")
    if candidate.length_hours is not None:
        parts.append(f"{candidate.length_hours:g} h")
    parts.append(f"{len(candidate.covers)} cover candidates")
    return " | ".join(parts)


def _sources(medium: Medium, http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    """Every SOURCE of the MEDIUM, the length SOURCE last. Games keep their named entry point."""
    if medium is Medium.GAME:
        return game_sources(http, keys)
    return all_sources(medium, http, keys)


def _meta_search(args: argparse.Namespace) -> None:
    settings = load_settings()
    with create_http_client(settings.data_dir) as http:
        for source in _sources(Medium(args.medium), http, settings.keys):
            print(f"== {source.name}")
            if source.disabled_reason:
                print(f"  disabled: {source.disabled_reason}")
                continue
            try:
                found = source.search(args.query, limit=args.limit)
            except SourceError as error:
                print(f"  error: {error}")
                continue
            for candidate in found or []:
                print(f"  {_describe(candidate)}")
            if not found:
                print("  no candidates")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mediary")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="start the server (also serves the built frontend)")
    serve.set_defaults(handler=_serve)
    seed = commands.add_parser("seed", help="add missing reference data (run after migrating)")
    seed.set_defaults(handler=_seed)
    importers = commands.add_parser("import", help="run an importer").add_subparsers(
        dest="importer", required=True
    )
    sheet = importers.add_parser("spreadsheet", help="the games spreadsheet (.xlsx)")
    sheet.add_argument("path", help="path to the .xlsx file")
    sheet.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    sheet.add_argument(
        "--covers", action="store_true", help="also import each row's picture as its cover"
    )
    sheet.set_defaults(handler=_import_spreadsheet)
    shopping = importers.add_parser(
        "shopping", help="the SHOPPING LIST from the spreadsheet's 'shoping spree' sheet"
    )
    shopping.add_argument("path", help="path to the .xlsx file")
    shopping.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    shopping.set_defaults(handler=_import_shopping)
    bosses = importers.add_parser(
        "bosses", help="the FromSoftware boss side dataset (.xlsx sheets or a CSV of items)"
    )
    bosses.add_argument("path", help="path to the .xlsx or .csv file")
    bosses.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    bosses.set_defaults(handler=_import_bosses)
    steam = importers.add_parser(
        "steam", help="owned games + playtime from the Steam Web API (key + SteamID64 in config)"
    )
    steam.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    steam.add_argument("--verbose", action="store_true", help="print progress as it goes")
    steam.set_defaults(handler=_import_steam)
    pages = importers.add_parser(
        "saved-pages", help="scores from saved Glitchwave / Metacritic / HLTB pages"
    )
    pages.add_argument("site", choices=saved_pages.SITES, help="the site the pages are from")
    pages.add_argument("path", help="a saved .html page, or a folder of them")
    pages.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    pages.set_defaults(handler=_import_saved_pages)
    for name, what, path_help in (
        ("letterboxd", "films from the Letterboxd export ZIP", "the export .zip (or its folder)"),
        ("filmweb", "films and TV shows from a filmweb-export CSV", "the .csv file"),
        ("rym", "albums from the RateYourMusic /musicexport CSV", "the .csv file"),
    ):
        films = importers.add_parser(name, help=what)
        films.add_argument("path", help=path_help)
        films.add_argument("--dry-run", action="store_true", help="report only, change nothing")
        films.add_argument("--verbose", action="store_true", help="print progress as it goes")
        films.set_defaults(handler=_import_films)
    generic = importers.add_parser(
        "csv", help="any MEDIUM from a CSV in the generic template (docs/generic_csv.md)"
    )
    generic.add_argument("path", help="the .csv file")
    generic.add_argument(
        "--file-id", required=True, help="a stable name for this file (re-runs key on it)"
    )
    generic.add_argument(
        "--scale",
        choices=generic_csv.load_generic_csv_settings().scales,
        help="the file's rating scale (default 0.5-5)",
    )
    generic.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    generic.add_argument("--verbose", action="store_true", help="print progress as it goes")
    generic.set_defaults(handler=_import_csv)
    enrich = commands.add_parser(
        "enrich", help="match unmatched games to metadata sources (unsure ones → import review)"
    )
    enrich.add_argument("medium", choices=MEDIA_WITH_SOURCES, help="the MEDIUM to enrich")
    enrich.add_argument("--limit", type=int, help="at most this many works")
    enrich.add_argument("--verbose", action="store_true", help="print each work as it goes")
    enrich.set_defaults(handler=_enrich)
    covers = commands.add_parser("covers", help="cover file upkeep").add_subparsers(
        dest="action", required=True
    )
    prune = covers.add_parser(
        "prune",
        help="delete cover files no cover uses (old crops, deleted entries); an older backup "
        "restored afterwards may miss some covers",
    )
    prune.add_argument("--dry-run", action="store_true", help="only count them")
    prune.add_argument("--verbose", action="store_true", help="list the files")
    prune.set_defaults(handler=_covers_prune)
    refetch = covers.add_parser(
        "refetch",
        help="re-fetch the covers whose current image came from one source (not hand-cropped)",
    )
    refetch.add_argument("--current-source", required=True, help="e.g. rawg")
    refetch.add_argument("--medium", choices=[m.value for m in Medium], help="only this MEDIUM")
    refetch.add_argument("--dry-run", action="store_true", help="only list them")
    refetch.add_argument("--verbose", action="store_true", help="print each entry's outcome")
    refetch.set_defaults(handler=_covers_refetch)
    meta = commands.add_parser("meta", help="query metadata sources").add_subparsers(
        dest="action", required=True
    )
    search = meta.add_parser("search", help="print candidates from every source")
    search.add_argument("medium", choices=MEDIA_WITH_SOURCES, help="the MEDIUM to search")
    search.add_argument("query", help="title to search for")
    search.add_argument("--limit", type=int, default=5, help="candidates per source")
    search.set_defaults(handler=_meta_search)
    return parser


def safe_console() -> None:
    """A redirected or non-UTF-8 Windows console (cp1252) can't encode 🏆, ❤️ or →: replace
    such characters instead of crashing, for every command and `--help` (stage 51)."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> None:
    safe_console()
    args = build_parser().parse_args(argv)
    args.handler(args)
