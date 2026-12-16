"""The `mediary` console script."""

import argparse

import uvicorn

from mediary.app import create_app
from mediary.config import load_settings


def _serve(_: argparse.Namespace) -> None:
    settings = load_settings()
    uvicorn.run(create_app(settings), host=settings.server.host, port=settings.server.port)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mediary")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="start the server (also serves the built frontend)")
    serve.set_defaults(handler=_serve)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.handler(args)
