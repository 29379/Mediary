"""Top per release year ranking (stage 45, ADR-0020) on crafted facts."""

import uuid
from itertools import count

from mediary.dashboards.facts import EntryFact, Facts, FavouriteFact, SessionFact
from mediary.dashboards.queries import PeriodMode, Scope, top_by_year
from mediary.library.enums import Medium, Status
from mediary.library.listing import CoverUrls

COVER = CoverUrls("thumb", "tile", True)
PERIOD = uuid.uuid4()
_sequence = count(1)


def session(
    quality: int | None, enjoyment: int | None, status: Status = Status.FINISHED
) -> SessionFact:
    return SessionFact(
        id=uuid.uuid4(),
        sequence=next(_sequence),
        status=status,
        period_id=None if status is Status.BACKLOG else PERIOD,
        quality=quality,
        enjoyment=enjoyment,
        unsplit=False,
        finish_date=None,
        progress_hours=None,
    )


def entry(title: str, *sessions: SessionFact) -> EntryFact:
    return EntryFact(uuid.uuid4(), title, 2020, None, COVER, tuple(sessions))


def facts(
    *entries: EntryFact, all_time: tuple[EntryFact, ...] = (), hearts: tuple[EntryFact, ...] = ()
) -> Facts:
    return Facts(
        medium=Medium.GAME,
        periods=(),
        entries=entries,
        all_time={e.id: i for i, e in enumerate(all_time)},
        favourites=tuple(
            FavouriteFact(PERIOD, e.sessions[-1].id, e.id, i) for i, e in enumerate(hearts)
        ),
    )


def ranked(found: Facts, share: float = 0.5) -> list[str]:
    [year] = top_by_year(found, Scope(PeriodMode.PLAYED), 10, share)
    return [item.title for item in year.items]


def test_the_blend_follows_the_share() -> None:
    critic = entry("A critic's pick", session(10, 4))  # quality 5★, enjoyment 2★
    fun = entry("B fun one", session(4, 10))
    found = facts(critic, fun)

    assert ranked(found, 0.8) == ["A critic's pick", "B fun one"]
    assert ranked(found, 0.2) == ["B fun one", "A critic's pick"]


def test_a_tie_on_the_blend_goes_to_the_less_weighted_rating() -> None:
    # At s = 0.5 both blend to 7: enjoyment decides first.
    more_fun = entry("Z more fun", session(6, 8))
    better = entry("A better made", session(8, 6))
    assert ranked(facts(better, more_fun), 0.5) == ["Z more fun", "A better made"]

    # s = 0.2: 0.2 q + 0.8 e. (8, 6) → 6.4; (4, 7) → 6.4. The less-weighted is quality.
    tie_a = entry("Z quality", session(8, 6))
    tie_b = entry("A enjoyment", session(4, 7))
    assert ranked(facts(tie_a, tie_b), 0.2) == ["Z quality", "A enjoyment"]

    # s = 0.8: 0.8 q + 0.2 e. (6, 8) → 6.4; (7, 4) → 6.4. The less-weighted is enjoyment.
    tie_c = entry("Z enjoyment", session(6, 8))
    tie_d = entry("A quality", session(7, 4))
    assert ranked(facts(tie_c, tie_d), 0.8) == ["Z enjoyment", "A quality"]


def test_then_replays_then_status_then_title() -> None:
    once = entry("A once", session(8, 8))
    twice = entry("Z twice", session(8, 8), session(8, 8))
    assert ranked(facts(once, twice)) == ["Z twice", "A once"]

    finished = entry("Z finished", session(8, 8))
    dropped = entry("A dropped", session(8, 8, Status.DROPPED))
    assert ranked(facts(dropped, finished)) == ["Z finished", "A dropped"]

    same_a = entry("Beta", session(8, 8))
    same_b = entry("alpha", session(8, 8))
    assert ranked(facts(same_a, same_b)) == ["alpha", "Beta"]  # only when everything ties


def test_a_backlog_replay_does_not_count() -> None:
    queued = entry("Z queued replay", session(8, 8), session(None, None, Status.BACKLOG))
    plain = entry("A plain", session(8, 8))
    assert ranked(facts(queued, plain)) == ["A plain", "Z queued replay"]


def test_missing_ratings() -> None:
    unrated = entry("A unrated", session(None, None))
    only_quality = entry("B only quality", session(6, None))
    both = entry("C both", session(6, 6))
    low = entry("D low", session(2, 2))
    # One rating is used alone (blend 6 = 6); then the missing enjoyment loses the tie-break.
    assert ranked(facts(unrated, only_quality, both, low)) == [
        "C both",
        "B only quality",
        "D low",
        "A unrated",
    ]


def test_hall_of_fame_tiers_come_first() -> None:
    star = entry("Z star", session(10, 10))
    trophy = entry("X trophy", session(2, 2))
    hearted = entry("Y heart", session(None, None))
    found = facts(star, trophy, hearted, all_time=(trophy,), hearts=(hearted,))
    assert ranked(found, 0.0) == ["X trophy", "Y heart", "Z star"]
    assert ranked(found, 1.0) == ["X trophy", "Y heart", "Z star"]
