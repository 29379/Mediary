"""Matching rules (pure): title normalisation, candidate scoring and WORK dedupe.

- An exact external ID shared with the WORK → accept.
- An exact normalised title (or alias / Polish title) + the year (± `year_tolerance`) → accept.
- Anything else → an IMPORT REVIEW item with the top candidates, or nothing if none is close.

Two WORKS are the same when they share any external ID. Otherwise a fingerprint (medium +
normalised title + year) only proposes a candidate for the user to confirm (README §5).
"""

import re
import tomllib
import unicodedata
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import StrEnum
from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt

from mediary.library.enums import Medium
from mediary.metadata.types import WorkCandidate


class MatchSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    year_tolerance: NonNegativeInt
    review_candidates: PositiveInt
    min_similarity: float = Field(ge=0, le=1)
    year_mismatch_factor: float = Field(ge=0, le=1)
    search_limit: PositiveInt
    detail_keys: tuple[str, ...]


@cache
def load_match_settings() -> MatchSettings:
    text = resources.files("mediary.imports").joinpath("defaults/matching.toml").read_text("utf-8")
    return MatchSettings.model_validate(tomllib.loads(text))


# --- title normalisation ---------------------------------------------------------------

# Letters NFKD does not split into base + accent.
_LETTERS = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ß": "ss", "æ": "ae", "œ": "oe"})
# Dropped without leaving a gap: "Assassin's" → "assassins", "Skyrim®" → "skyrim".
_GLUED = re.compile("['\u2019\u2018`\u00b4\u2122\u00ae\u00a9]")
_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
# Subtitle separators: a colon, or a dash with spaces around it.
_SUBTITLE = re.compile("\\s*:\\s*|\\s+[-\u2013\u2014]+\\s+")
_NOT_ALNUM = re.compile(r"[^a-z0-9]+")
_ROMAN = {"i": 1, "v": 5, "x": 10}
# Roman numerals are read up to this value; "i" alone stays a word (as in "I Am Alive").
_ROMAN_MAX = 20


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold().translate(_LETTERS))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def roman_to_int(token: str) -> int | None:
    """A Roman numeral from 2 to 20 (lower case) as an int, otherwise None."""
    if not token or any(char not in _ROMAN for char in token):
        return None
    total = 0
    for char, following in zip(token, [*token[1:], ""], strict=True):
        value = _ROMAN[char]
        total += -value if following and _ROMAN[following] > value else value
    canonical = _int_to_roman(total) if 0 < total <= _ROMAN_MAX else None
    return total if canonical == token and total >= 2 else None


def _int_to_roman(number: int) -> str:
    result = ""
    for value, numeral in ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while number >= value:
            result += numeral
            number -= value
    return result


def _words(part: str) -> list[str]:
    words = [word for word in _NOT_ALNUM.split(part) if word]
    if words and words[0] == "the":
        words = words[1:]
    numeral = (roman_to_int(word) for word in words)
    return [str(value) if value else word for word, value in zip(words, numeral, strict=True)]


def normalise_title(title: str) -> str:
    """The comparison key of a title: case, diacritics, apostrophes, `&`, bracketed notes,
    punctuation, a leading `The` (also after a subtitle separator) and Roman numerals
    (II-XX → digits) are all evened out. `The Witcher III: The Wild Hunt` → `witcher 3 wild hunt`.
    """
    text = _strip_accents(title)
    text = _GLUED.sub("", text).replace("&", " and ").replace("+", " and ")
    text = _BRACKETS.sub(" ", text)
    words = [word for part in _SUBTITLE.split(text) for word in _words(part)]
    return " ".join(words)


# Between the names of one credit: "A, B & C", "A and B", "A feat. B", "A x B", "A / B".
_CREDIT_SPLIT = re.compile(
    r"\s*[,&+/;]\s*|\s+(?:and|feat\.?|ft\.?|featuring|with|x|vs\.?)\s+", re.IGNORECASE
)


def creator_keys(names: Iterable[str]) -> set[str]:
    """Normalised keys of creator credits (album artists): each whole credit and each name
    in it, so "21 Savage, Offset & Metro Boomin" meets a list of the three names."""
    keys: set[str] = set()
    for name in names:
        for part in (name, *_CREDIT_SPLIT.split(name)):
            key = normalise_title(part)
            if key:
                keys.add(key)
    return keys


def detail_names(details: Mapping[str, object], key: str | None) -> list[str]:
    """The names in a WORK's or hit's creator detail (a list of names, or one string)."""
    value = details.get(key) if key else None
    if isinstance(value, str):
        return [value]
    if isinstance(value, list | tuple):
        return [name for name in value if isinstance(name, str)]
    return []


def agrees_on_creator(wanted: set[str], hit: WorkCandidate, creator_key: str | None) -> bool:
    """Whether a hit may match a WORK whose makers' `creator_keys` are `wanted`: true when
    either side names none, else they must share a name."""
    if not wanted:
        return True
    names = creator_keys(detail_names(hit.details, creator_key))
    return not names or not names.isdisjoint(wanted)


def search_query(title: str, creators: Sequence[str], with_creator: bool) -> str:
    """ "creator title" when the MEDIUM searches that way (`search_with_creator`, media.toml)
    and the SOURCE takes it (`metadata.types.takes_creator`), else the title alone."""
    return f"{' '.join(creators)} {title}" if with_creator and creators else title


def candidate_keys(candidate: WorkCandidate) -> set[str]:
    titles = [candidate.title, candidate.polish_title or "", *candidate.aliases]
    return {key for key in map(normalise_title, titles) if key}


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio() if a and b else 0.0


# --- scoring ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LocalWork:
    """What the library knows about a WORK, as the matcher sees it."""

    title: str
    year: int | None = None
    polish_title: str | None = None
    external_ids: Mapping[str, str] = field(default_factory=dict)

    @property
    def keys(self) -> set[str]:
        return {key for key in map(normalise_title, [self.title, self.polish_title or ""]) if key}


class Decision(StrEnum):
    ACCEPT = "accept"
    REVIEW = "review"
    NONE = "none"  # no candidate is close enough to show


class Reason(StrEnum):
    EXTERNAL_ID = "external_id"
    TITLE_YEAR = "title_year"
    AMBIGUOUS = "ambiguous"  # several exact title + year hits from one source
    FUZZY = "fuzzy"
    NO_CANDIDATES = "no_candidates"


@dataclass(frozen=True)
class Scored:
    candidate: WorkCandidate
    score: float  # 0-1, title similarity reduced for a year mismatch


@dataclass(frozen=True)
class MatchResult:
    decision: Decision
    reason: Reason
    accepted: WorkCandidate | None = None
    ranked: tuple[Scored, ...] = ()  # best first, at most `review_candidates`


def shares_id(ids: Mapping[str, str], candidate: WorkCandidate) -> bool:
    return any(ids.get(source) == value for source, value in candidate.external_ids.items())


def year_matches(local: int | None, other: int | None, tolerance: int) -> bool:
    return local is not None and other is not None and abs(local - other) <= tolerance


def score(local: LocalWork, candidate: WorkCandidate, settings: MatchSettings) -> float:
    best = max(
        (similarity(mine, theirs) for mine in local.keys for theirs in candidate_keys(candidate)),
        default=0.0,
    )
    both_known = local.year is not None and candidate.year is not None
    if both_known and not year_matches(local.year, candidate.year, settings.year_tolerance):
        best *= settings.year_mismatch_factor
    return round(best, 4)


def is_exact(local: LocalWork, candidate: WorkCandidate, settings: MatchSettings) -> bool:
    same_title = bool(local.keys & candidate_keys(candidate))
    return same_title and year_matches(local.year, candidate.year, settings.year_tolerance)


def rank(
    local: LocalWork, candidates: Iterable[WorkCandidate], settings: MatchSettings
) -> tuple[Scored, ...]:
    """Candidates scoring at least `min_similarity`, best first, with candidates describing
    the same WORK (a shared external ID) collapsed into the better one."""
    scored = sorted(
        (Scored(candidate, score(local, candidate, settings)) for candidate in candidates),
        key=lambda item: -item.score,
    )
    kept: list[Scored] = []
    for item in scored:
        if item.score < settings.min_similarity:
            break
        if any(shares_id(other.candidate.external_ids, item.candidate) for other in kept):
            continue
        kept.append(item)
        if len(kept) == settings.review_candidates:
            break
    return tuple(kept)


def match(
    local: LocalWork, candidates: Sequence[WorkCandidate], settings: MatchSettings
) -> MatchResult:
    """Decide how `candidates` (typically one SOURCE's search hits) relate to `local`."""
    ranked = rank(local, candidates, settings)
    by_id = next((c for c in candidates if shares_id(local.external_ids, c)), None)
    if by_id is not None:
        return MatchResult(Decision.ACCEPT, Reason.EXTERNAL_ID, by_id, ranked)
    exact = [c for c in candidates if is_exact(local, c, settings)]
    if exact:
        first = exact[0]
        rivals = [
            c for c in exact if c.source == first.source and not shares_id(c.external_ids, first)
        ]
        if not rivals:
            return MatchResult(Decision.ACCEPT, Reason.TITLE_YEAR, first, ranked)
        return MatchResult(Decision.REVIEW, Reason.AMBIGUOUS, None, ranked)
    if ranked:
        return MatchResult(Decision.REVIEW, Reason.FUZZY, None, ranked)
    return MatchResult(Decision.NONE, Reason.NO_CANDIDATES)


# --- WORK dedupe -----------------------------------------------------------------------

type IdIndex = Mapping[tuple[str, str], uuid.UUID]  # (source, value) → WORK id


class DedupeBy(StrEnum):
    EXTERNAL_ID = "external_id"  # certain: the same WORK
    FINGERPRINT = "fingerprint"  # a candidate for the user to confirm


@dataclass(frozen=True)
class SameWork:
    work_id: uuid.UUID
    by: DedupeBy
    shared: tuple[str, str] | None = None  # the shared (source, value) for an ID match


def fingerprint(medium: Medium, title: str, year: int | None) -> str:
    return f"{medium.value}|{normalise_title(title)}|{year if year is not None else ''}"


def work_with_shared_id(
    ids: Mapping[str, str], index: IdIndex, exclude: uuid.UUID | None = None
) -> SameWork | None:
    for pair in ids.items():
        work_id = index.get(pair)
        if work_id is not None and work_id != exclude:
            return SameWork(work_id, DedupeBy.EXTERNAL_ID, pair)
    return None


def find_same_work(
    ids: Mapping[str, str],
    print_: str,
    index: IdIndex,
    fingerprints: Mapping[str, uuid.UUID],
    exclude: uuid.UUID | None = None,
) -> SameWork | None:
    """The WORK sharing an external ID, else the one with the same fingerprint, else None."""
    by_id = work_with_shared_id(ids, index, exclude)
    if by_id is not None:
        return by_id
    work_id = fingerprints.get(print_)
    if work_id is not None and work_id != exclude:
        return SameWork(work_id, DedupeBy.FINGERPRINT)
    return None
