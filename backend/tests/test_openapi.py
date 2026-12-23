import json

from mediary.openapi import schema_json


def test_schema_lists_health_route() -> None:
    assert "/api/health" in json.loads(schema_json())["paths"]


def test_schema_names_are_unique() -> None:
    """Two models with one name get module-path names (`mediary__api__…`), which renames the
    frontend's `Schemas['…']` types under it (stage 43 hit this with `CandidateOut`)."""
    names = json.loads(schema_json())["components"]["schemas"]
    assert [name for name in names if name.startswith("mediary__")] == []
