"""The `mediary` console script."""

import argparse

import uvicorn

from mediary.app import create_app
from mediary.config import load_settings
from mediary.db import create_db_engine, database_url, session_factory
from mediary.library.seed import seed_platforms


def _serve(_: argparse.Namespace) -> None:
    settings = load_settings()
    uvicorn.run(create_app(settings), host=settings.server.host, port=settings.server.port)


def _seed(_: argparse.Namespace) -> None:
    engine = create_db_engine(database_url(load_settings().data_dir))
    try:
        with session_factory(engine).begin() as db:
            added = seed_platforms(db)
    finally:
        engine.dispose()
    print(f"Platforms added: {', '.join(added) if added else 'none (already seeded)'}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mediary")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="start the server (also serves the built frontend)")
    serve.set_defaults(handler=_serve)
    seed = commands.add_parser("seed", help="add missing reference data (run after migrating)")
    seed.set_defaults(handler=_seed)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.handler(args)
