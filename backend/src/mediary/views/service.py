"""Database operations on SORT POLICIES and VIEWS. Callers commit; functions only flush."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.library.enums import Medium
from mediary.sorting.policy import SortPolicyConfig
from mediary.sorting.settings import (
    ALL_SCOPE,
    PolicyScope,
    SortDefaults,
    load_sort_defaults,
    scope_of,
)
from mediary.views.models import SortPolicy, SortPolicyDefault, View, ViewLayout


class DuplicateNameError(ValueError):
    pass


class PolicyInUseError(ValueError):
    """The policy is the default of a scope; set another default first."""


def all_scopes() -> list[PolicyScope]:
    return [ALL_SCOPE, *Medium]


# --- SORT POLICIES ---------------------------------------------------------------------------


def policy_config(policy: SortPolicy) -> SortPolicyConfig:
    return SortPolicyConfig.model_validate(policy.config)


def list_policies(db: Session) -> list[SortPolicy]:
    return list(db.scalars(select(SortPolicy).order_by(SortPolicy.name)))


def get_policy(db: Session, policy_id: uuid.UUID) -> SortPolicy | None:
    return db.get(SortPolicy, policy_id)


def _check_policy_name(db: Session, name: str, own_id: uuid.UUID | None = None) -> None:
    found = db.scalar(select(SortPolicy.id).where(SortPolicy.name == name))
    if found is not None and found != own_id:
        raise DuplicateNameError(f"a sort policy named {name!r} exists")


def create_policy(db: Session, name: str, config: SortPolicyConfig) -> SortPolicy:
    _check_policy_name(db, name)
    policy = SortPolicy(name=name, config=config.model_dump(mode="json"))
    db.add(policy)
    db.flush()
    return policy


def update_policy(
    db: Session,
    policy: SortPolicy,
    *,
    name: str | None = None,
    config: SortPolicyConfig | None = None,
) -> SortPolicy:
    if name is not None:
        _check_policy_name(db, name, policy.id)
        policy.name = name
    if config is not None:
        policy.config = config.model_dump(mode="json")
    db.flush()
    return policy


def delete_policy(db: Session, policy: SortPolicy) -> None:
    scopes = db.scalars(
        select(SortPolicyDefault.scope).where(SortPolicyDefault.policy_id == policy.id)
    ).all()
    if scopes:
        raise PolicyInUseError(f"the policy is the default for {', '.join(sorted(scopes))}")
    db.delete(policy)
    db.flush()


def policy_defaults(db: Session) -> dict[str, uuid.UUID]:
    """Scope ("all" or a MEDIUM) → its default policy id."""
    return {row.scope: row.policy_id for row in db.scalars(select(SortPolicyDefault))}


def set_default(db: Session, scope: PolicyScope, policy: SortPolicy) -> None:
    row = db.scalar(select(SortPolicyDefault).where(SortPolicyDefault.scope == str(scope)))
    if row is None:
        db.add(SortPolicyDefault(scope=str(scope), policy_id=policy.id))
    else:
        row.policy_id = policy.id
    db.flush()


def default_policy(db: Session, medium: Medium | None) -> SortPolicy | None:
    """The MEDIUM's default policy, else the global one."""
    defaults = policy_defaults(db)
    policy_id = defaults.get(str(scope_of(medium))) or defaults.get(ALL_SCOPE)
    return None if policy_id is None else db.get(SortPolicy, policy_id)


def resolve_policy(
    db: Session, medium: Medium | None, view: View | None = None
) -> SortPolicy | None:
    """The VIEW's own policy, else the default for its medium (or the given one), else global."""
    if view is not None and view.policy is not None:
        return view.policy
    return default_policy(db, view.medium if view is not None else medium)


# --- VIEWS -----------------------------------------------------------------------------------


def list_views(db: Session, medium: Medium | None = None) -> list[View]:
    query = select(View).order_by(View.name)
    if medium is not None:
        query = query.where(View.medium == medium)
    return list(db.scalars(query))


def get_view(db: Session, view_id: uuid.UUID) -> View | None:
    return db.get(View, view_id)


def _check_view_name(db: Session, name: str, own_id: uuid.UUID | None = None) -> None:
    found = db.scalar(select(View.id).where(View.name == name))
    if found is not None and found != own_id:
        raise DuplicateNameError(f"a view named {name!r} exists")


def save_view(
    db: Session,
    view: View | None,
    *,
    name: str,
    medium: Medium | None,
    layout: ViewLayout,
    columns: list[str],
    filters: dict[str, Any],
    policy_id: uuid.UUID | None,
) -> View:
    """Create a VIEW (`view` None) or replace an existing one's settings."""
    _check_view_name(db, name, view.id if view is not None else None)
    if policy_id is not None and db.get(SortPolicy, policy_id) is None:
        raise LookupError("sort policy not found")
    if view is None:
        view = View()
        db.add(view)
    view.name = name
    view.medium = medium
    view.layout = layout
    view.columns = list(columns)
    view.filters = dict(filters)
    view.policy_id = policy_id
    db.flush()
    db.refresh(view)
    return view


def delete_view(db: Session, view: View) -> None:
    db.delete(view)
    db.flush()


# --- Seeding ---------------------------------------------------------------------------------


def seed_policies(db: Session, defaults: SortDefaults | None = None) -> list[str]:
    """Add missing default policies by name, and fill every scope that has no default.

    Returns the names of the policies added. Existing policies and defaults are left alone.
    """
    seed = defaults if defaults is not None else load_sort_defaults()
    existing = {policy.name: policy for policy in list_policies(db)}
    added: list[str] = []
    for spec in seed.policy:
        if spec.name not in existing:
            existing[spec.name] = create_policy(db, spec.name, spec.config())
            added.append(spec.name)
    current = policy_defaults(db)
    for spec in seed.policy:
        for scope in spec.default_for:
            if str(scope) not in current:
                set_default(db, scope, existing[spec.name])
                current[str(scope)] = existing[spec.name].id
    return added
