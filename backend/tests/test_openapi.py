import json

from mediary.openapi import schema_json


def test_schema_lists_health_route() -> None:
    assert "/api/health" in json.loads(schema_json())["paths"]
