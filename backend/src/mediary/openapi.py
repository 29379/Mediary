"""Write the OpenAPI schema as JSON: `python -m mediary.openapi [output-path]`.

Used by the frontend's `npm run gen:api`; needs no running server.
"""

import json
import sys
from pathlib import Path

from mediary.app import create_app


def schema_json() -> str:
    return json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> None:
    text = schema_json()
    if argv:
        Path(argv[0]).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
