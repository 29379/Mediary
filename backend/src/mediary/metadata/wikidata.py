"""Wikidata client (no key): `wbsearchentities` in each search language, then one SPARQL
query for the hits' labels (en + pl), publication dates, image, classes and cross-ids."""

import re
from collections import defaultdict
from typing import Any

from mediary.library.enums import Medium
from mediary.metadata.dates import PartialDate, earliest, parse_wikidata
from mediary.metadata.http import HttpClient, Params, fetch_json
from mediary.metadata.settings import WikidataSettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate

SOURCE = "wikidata"
ENTITY_PREFIX = "http://www.wikidata.org/entity/"
QID = re.compile(r"Q\d+")
COMMONS_FILE = "https://commons.wikimedia.org/wiki/Special:FilePath/"

type Rows = dict[str, list[tuple[str, str, str | None]]]  # qid → (key, value, precision)


class WikidataClient:
    name = SOURCE

    def __init__(
        self, http: HttpClient, medium: Medium, settings: WikidataSettings | None = None
    ) -> None:
        self._http = http
        self._settings = settings or load_metadata_settings().wikidata
        self._medium = medium
        self._classes = frozenset(self._settings.classes.get(medium.value, ()))

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Hits from every search language (in order, deduplicated) that are instances of
        the medium's classes. Hits are over-fetched because the class filter drops some."""
        qids: list[str] = []
        for language in self._settings.search_languages:
            params: Params = {
                "action": "wbsearchentities",
                "search": query,
                "language": language,
                "uselang": language,
                "type": "item",
                "limit": min(limit * 2, 50),
                "format": "json",
            }
            data = fetch_json(self._http, SOURCE, self._settings.api_url, params)
            qids.extend(hit["id"] for hit in data.get("search", []) if hit["id"] not in qids)
        candidates = self._candidates(qids)
        return [c for c in candidates if self._in_medium(c)][:limit]

    def details(self, source_id: str) -> WorkCandidate | None:
        found = self._candidates([source_id]) if QID.fullmatch(source_id) else []
        return found[0] if found else None

    def _in_medium(self, candidate: WorkCandidate) -> bool:
        return not self._classes or bool(self._classes & set(candidate.details["instance_of"]))

    def _candidates(self, qids: list[str]) -> list[WorkCandidate]:
        qids = [qid for qid in qids if QID.fullmatch(qid)]
        if not qids:
            return []
        params = {"query": build_query(qids, self._settings), "format": "json"}
        data = fetch_json(self._http, SOURCE, self._settings.sparql_url, params)
        rows = group_rows(data)
        return [
            parse_item(qid, rows[qid], self._settings, self._medium)
            for qid in qids
            if rows.get(qid)
        ]


def build_query(qids: list[str], settings: WikidataSettings) -> str:
    """Long form: one row per (item, key, value), so multi-valued properties never multiply."""
    items = " ".join(f"wd:{qid}" for qid in qids)
    properties = " ".join(
        f'("{key}" wdt:{prop})' for key, prop in sorted(settings.properties.items())
    )
    languages = ", ".join(f'"{lang}"' for lang in settings.search_languages)
    return f"""SELECT ?item ?key ?value ?precision WHERE {{
  VALUES ?item {{ {items} }}
  {{ VALUES (?key ?property) {{ {properties} ("image" wdt:P18) }} ?item ?property ?value . }}
  UNION {{ ?item rdfs:label ?value . FILTER(LANG(?value) IN ({languages}))
           BIND(CONCAT("label:", LANG(?value)) AS ?key) }}
  UNION {{ ?item wdt:P31 ?value . BIND("instance_of" AS ?key) }}
  UNION {{ ?item p:P577/psv:P577 ?node . ?node wikibase:timeValue ?value ;
           wikibase:timePrecision ?precision . BIND("released" AS ?key) }}
}}"""


def group_rows(data: dict[str, Any]) -> Rows:
    rows: Rows = defaultdict(list)
    for binding in data.get("results", {}).get("bindings", []):
        qid = binding["item"]["value"].removeprefix(ENTITY_PREFIX)
        precision = binding.get("precision", {}).get("value")
        rows[qid].append((binding["key"]["value"], binding["value"]["value"], precision))
    return rows


def parse_item(
    qid: str,
    rows: list[tuple[str, str, str | None]],
    settings: WikidataSettings,
    medium: Medium,
) -> WorkCandidate:
    """One hit as a candidate. Only the external IDs `medium_ids` allows for `medium` are kept:
    an item may link related works of another medium (its soundtrack's MusicBrainz ID)."""
    values: dict[str, list[str]] = defaultdict(list)
    dates: list[PartialDate] = []
    for key, value, precision in rows:
        if key == "released":
            dates.append(parse_wikidata(value, int(precision or 0)))
        elif value not in values[key]:
            values[key].append(value)
    english = _first(values, "label:en")
    polish = _first(values, "label:pl")
    title = english or polish or next(iter(_labels(values)), qid)
    released, precision = earliest(dates)
    external_ids = {SOURCE: qid}
    id_keys = settings.medium_ids.get(medium.value, ())
    external_ids.update({key: values[key][0] for key in id_keys if values.get(key)})
    return WorkCandidate(
        source=SOURCE,
        source_id=qid,
        title=title,
        polish_title=polish if polish and polish != title else None,
        release_date=released,
        release_precision=precision,
        external_ids=external_ids,
        covers=tuple(_image(url, settings) for url in values.get("image", [])[:1]),
        details={
            "instance_of": [value.removeprefix(ENTITY_PREFIX) for value in values["instance_of"]]
        },
    )


def _first(values: dict[str, list[str]], key: str) -> str | None:
    found = values.get(key)
    return found[0] if found else None


def _labels(values: dict[str, list[str]]) -> list[str]:
    return [items[0] for key, items in values.items() if key.startswith("label:") and items]


def _image(url: str, settings: WikidataSettings) -> CoverCandidate:
    """P18 is a Commons `Special:FilePath` URL; ask Commons for a scaled-down copy."""
    name = url.rsplit("/", 1)[-1]  # already percent-encoded
    return CoverCandidate(f"{COMMONS_FILE}{name}?width={settings.image_width}", SOURCE, "image")
