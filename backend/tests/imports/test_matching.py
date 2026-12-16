import uuid
from datetime import date

import pytest

from mediary.imports.matching import (
    Decision,
    DedupeBy,
    LocalWork,
    MatchSettings,
    Reason,
    find_same_work,
    fingerprint,
    load_match_settings,
    match,
    normalise_title,
    rank,
    roman_to_int,
)
from mediary.library.enums import DatePrecision, Medium
from mediary.metadata.types import WorkCandidate


@pytest.fixture
def settings() -> MatchSettings:
    return load_match_settings()


def hit(
    title: str,
    year: int | None = None,
    *,
    source: str = "steam",
    source_id: str = "1",
    ids: dict[str, str] | None = None,
    polish: str | None = None,
    aliases: tuple[str, ...] = (),
) -> WorkCandidate:
    return WorkCandidate(
        source=source,
        source_id=source_id,
        title=title,
        polish_title=polish,
        aliases=aliases,
        release_date=date(year, 1, 1) if year else None,
        release_precision=DatePrecision.YEAR if year else DatePrecision.UNKNOWN,
        external_ids=ids if ids is not None else {source: source_id},
    )


@pytest.mark.parametrize(
    ("title", "key"),
    [
        ("Pokémon HeartGold", "pokemon heartgold"),
        ("Różowa Pantera: Po Skarb się Wybiera", "rozowa pantera po skarb sie wybiera"),
        ("102 Dalmatyńczyki: Psiaki na pomoc", "102 dalmatynczyki psiaki na pomoc"),
        ("Łódź Story", "lodz story"),
        ("The Witcher III: The Wild Hunt", "witcher 3 wild hunt"),
        ("The Witcher 3 - Wild Hunt", "witcher 3 wild hunt"),
        ("Assassin's Creed II", "assassins creed 2"),
        ("Assassin\N{RIGHT SINGLE QUOTATION MARK}s Creed 2", "assassins creed 2"),
        ("Might&Magic VI", "might and magic 6"),
        ("The Elder Scrolls V: Skyrim®", "elder scrolls 5 skyrim"),
        ("Spider-Man 2", "spider man 2"),
        ("God of War (2018)", "god of war"),
        ("Xenoblade Chronicles (1/Definitive Edition)", "xenoblade chronicles"),
        ("I Am Alive", "i am alive"),  # a lone "I" is a word, not a numeral
        ("Mix Master", "mix master"),  # not a numeral from 2 to 20
    ],
)
def test_normalise_title(title: str, key: str) -> None:
    assert normalise_title(title) == key


def test_roman_numerals() -> None:
    assert [roman_to_int(t) for t in ("ii", "iv", "ix", "xiv", "xx")] == [2, 4, 9, 14, 20]
    assert [roman_to_int(t) for t in ("i", "iiii", "vx", "xxi", "civ", "")] == [None] * 6


def test_pokemon_sheet_style_title_matches_the_wikidata_label(settings: MatchSettings) -> None:
    local = LocalWork("Pokemon Heartgold & Soulsilver (II)", 2009)
    wikidata = hit("Pokémon HeartGold and SoulSilver", 2009, source="wikidata", source_id="Q1")
    result = match(local, [wikidata], settings)
    assert (result.decision, result.reason) == (Decision.ACCEPT, Reason.TITLE_YEAR)


def test_polish_title_and_aliases_count_as_exact(settings: MatchSettings) -> None:
    local = LocalWork("Hugo: Tropikalna Wyspa", 2001)
    by_polish = hit("Hugo: Jungle Island", 2001, polish="Hugo: Tropikalna Wyspa")
    by_alias = hit("Hugo 2", 2001, aliases=("Hugo - Tropikalna wyspa",), source_id="2")
    assert match(local, [by_polish], settings).accepted is by_polish
    assert match(local, [by_alias], settings).accepted is by_alias


def test_sequel_numbers_are_not_confused(settings: MatchSettings) -> None:
    local = LocalWork("Luigi's Mansion 3", 2019)
    hits = [
        hit("Luigi's Mansion", 2001, source_id="1"),
        hit("Luigi's Mansion 2 HD", 2024, source_id="2"),
        hit("Luigi's Mansion 3", 2019, source_id="3"),
    ]
    assert match(local, hits, settings).accepted is hits[2]
    # Without the right sequel only a review remains, never a wrong accept.
    result = match(local, hits[:2], settings)
    assert result.decision is Decision.REVIEW
    assert result.accepted is None


def test_numbered_sequel_matches_its_roman_form(settings: MatchSettings) -> None:
    local = LocalWork("Kingdom Come: Deliverance 2", 2025)
    found = hit("Kingdom Come: Deliverance II", 2025)
    assert match(local, [found], settings).decision is Decision.ACCEPT


def test_external_id_wins_over_titles(settings: MatchSettings) -> None:
    local = LocalWork("Outer Wilds", 2019, external_ids={"steam": "753640"})
    renamed = hit("OUTER WILDS (Archaeologist Edition)", 2020, source_id="753640")
    result = match(local, [hit("Outer Wilds", 2019, source_id="9"), renamed], settings)
    assert (result.accepted, result.reason) == (renamed, Reason.EXTERNAL_ID)


def test_year_tolerance(settings: MatchSettings) -> None:
    assert settings.year_tolerance == 1
    local = LocalWork("Outer Wilds", 2019)
    assert match(local, [hit("Outer Wilds", 2020)], settings).decision is Decision.ACCEPT
    off = match(local, [hit("Outer Wilds", 2022)], settings)
    assert (off.decision, off.reason) == (Decision.REVIEW, Reason.FUZZY)
    assert off.ranked[0].score == pytest.approx(settings.year_mismatch_factor)


def test_unknown_year_is_never_exact(settings: MatchSettings) -> None:
    result = match(LocalWork("Hollow Knight Silksong"), [hit("Hollow Knight Silksong")], settings)
    assert result.decision is Decision.REVIEW


def test_two_exact_hits_from_one_source_are_ambiguous(settings: MatchSettings) -> None:
    local = LocalWork("Need for Speed: Most Wanted", 2012)
    hits = [hit("Need for Speed Most Wanted", 2012, source_id=str(n)) for n in (1, 2)]
    result = match(local, hits, settings)
    assert (result.decision, result.reason) == (Decision.REVIEW, Reason.AMBIGUOUS)


def test_nothing_close_gives_no_review(settings: MatchSettings) -> None:
    result = match(LocalWork("Celeste", 2018), [hit("Totally Different", 2018)], settings)
    assert (result.decision, result.reason) == (Decision.NONE, Reason.NO_CANDIDATES)
    assert match(LocalWork("Celeste", 2018), [], settings).decision is Decision.NONE


def test_rank_keeps_the_top_five_and_collapses_shared_ids(settings: MatchSettings) -> None:
    local = LocalWork("Star Wars Battlefront", 2004)
    hits = [hit(f"Star Wars Battlefront {n}", 2004 + n, source_id=str(n)) for n in range(2, 9)]
    same_as_first = hit(
        "Star Wars Battlefront 2", 2006, source="wikidata", source_id="Q2", ids={"steam": "2"}
    )
    ranked = rank(local, [*hits, same_as_first], settings)
    assert len(ranked) == settings.review_candidates
    assert [s.score for s in ranked] == sorted((s.score for s in ranked), reverse=True)
    assert all(item.candidate is not same_as_first for item in ranked)


def test_dedupe_by_shared_id_then_fingerprint() -> None:
    first, second = uuid.uuid4(), uuid.uuid4()
    index = {("steam", "753640"): first}
    prints = {fingerprint(Medium.GAME, "The Witcher 3: Wild Hunt", 2015): second}

    by_id = find_same_work({"steam": "753640", "wikidata": "Q1"}, "x", index, prints)
    assert by_id is not None
    assert (by_id.work_id, by_id.by, by_id.shared) == (
        first,
        DedupeBy.EXTERNAL_ID,
        ("steam", "753640"),
    )

    print_ = fingerprint(Medium.GAME, "Witcher III - Wild Hunt", 2015)
    by_print = find_same_work({"steam": "1"}, print_, index, prints)
    assert by_print is not None
    assert (by_print.work_id, by_print.by) == (second, DedupeBy.FINGERPRINT)

    assert find_same_work({}, print_, index, prints, exclude=second) is None
    other_year = fingerprint(Medium.GAME, "Witcher III - Wild Hunt", 2016)
    assert find_same_work({}, other_year, index, prints) is None
