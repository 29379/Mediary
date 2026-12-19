import pytest
from sqlalchemy.orm import Session

from mediary.library.enums import Medium
from mediary.sorting.policy import GroupRule, SortField, SortKey, SortPolicyConfig
from mediary.sorting.score import ScoreWeights
from mediary.views import service
from mediary.views.models import ViewLayout


def _config(label: str = "All") -> SortPolicyConfig:
    return SortPolicyConfig(
        groups=(GroupRule(key="all", label=label),),
        sort=(SortKey(key=SortField.TITLE),),
        weights=ScoreWeights(length=0.1, priority=1, owned=0),
    )


def test_seed_adds_library_order_as_every_default_once(db: Session) -> None:
    assert service.seed_policies(db) == ["Library order", "Spreadsheet order"]
    assert service.seed_policies(db) == []
    policy = next(p for p in service.list_policies(db) if p.name == "Library order")
    defaults = service.policy_defaults(db)
    assert set(defaults) == {"all", *Medium}
    assert set(defaults.values()) == {policy.id}
    assert service.policy_config(policy).weights == ScoreWeights(length=0.05, priority=1.5, owned=0)


def test_seed_keeps_a_users_default(db: Session) -> None:
    mine = service.create_policy(db, "Mine", _config())
    service.set_default(db, Medium.GAME, mine)
    service.seed_policies(db)
    assert service.policy_defaults(db)[Medium.GAME] == mine.id


def test_policy_round_trip_and_rename(db: Session) -> None:
    policy = service.create_policy(db, "Mine", _config())
    service.update_policy(db, policy, name="Renamed", config=_config("Everything"))
    stored = service.get_policy(db, policy.id)
    assert stored is not None
    assert stored.name == "Renamed"
    assert service.policy_config(stored).groups[0].label == "Everything"


def test_duplicate_policy_name_is_refused(db: Session) -> None:
    service.create_policy(db, "Mine", _config())
    other = service.create_policy(db, "Other", _config())
    with pytest.raises(service.DuplicateNameError):
        service.create_policy(db, "Mine", _config())
    with pytest.raises(service.DuplicateNameError):
        service.update_policy(db, other, name="Mine")


def test_default_policy_cannot_be_deleted(db: Session) -> None:
    service.seed_policies(db)
    seeded = next(p for p in service.list_policies(db) if p.name == "Library order")
    with pytest.raises(service.PolicyInUseError):
        service.delete_policy(db, seeded)
    spare = service.create_policy(db, "Spare", _config())
    service.delete_policy(db, spare)
    assert [p.name for p in service.list_policies(db)] == ["Library order", "Spreadsheet order"]


def test_resolve_policy_order(db: Session) -> None:
    service.seed_policies(db)
    seeded = service.list_policies(db)[0]
    games = service.create_policy(db, "Games", _config())
    own = service.create_policy(db, "Own", _config())
    service.set_default(db, Medium.GAME, games)

    assert service.resolve_policy(db, None) is seeded
    assert service.resolve_policy(db, Medium.BOOK) is seeded
    assert service.resolve_policy(db, Medium.GAME) is games

    view = service.save_view(
        db,
        None,
        name="Games",
        medium=Medium.GAME,
        layout=ViewLayout.TABLE,
        columns=["title"],
        filters={},
        policy_id=None,
    )
    assert service.resolve_policy(db, None, view) is games
    service.save_view(
        db,
        view,
        name="Games",
        medium=Medium.GAME,
        layout=ViewLayout.GRID,
        columns=["title"],
        filters={},
        policy_id=own.id,
    )
    assert service.resolve_policy(db, None, view) is own


def test_deleting_a_views_policy_falls_back_to_the_default(db: Session) -> None:
    service.seed_policies(db)
    own = service.create_policy(db, "Own", _config())
    view = service.save_view(
        db,
        None,
        name="V",
        medium=Medium.GAME,
        layout=ViewLayout.TABLE,
        columns=[],
        filters={},
        policy_id=own.id,
    )
    service.delete_policy(db, own)
    db.expire_all()
    assert view.policy_id is None
    assert service.resolve_policy(db, None, view) is service.list_policies(db)[0]


def test_views_filtered_by_medium(db: Session) -> None:
    for name, medium in [("Games", Medium.GAME), ("Books", Medium.BOOK), ("All", None)]:
        service.save_view(
            db,
            None,
            name=name,
            medium=medium,
            layout=ViewLayout.TABLE,
            columns=[],
            filters={},
            policy_id=None,
        )
    assert [v.name for v in service.list_views(db)] == ["All", "Books", "Games"]
    assert [v.name for v in service.list_views(db, Medium.GAME)] == ["Games"]
