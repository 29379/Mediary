"""SORT POLICY and VIEW CRUD (thin; logic in mediary.views.service)."""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from mediary.api.deps import Db
from mediary.library.enums import Medium
from mediary.sorting.policy import SortPolicyConfig
from mediary.sorting.settings import PolicyScope
from mediary.views import service
from mediary.views.models import SortPolicy, View, ViewLayout

policy_router = APIRouter(prefix="/api/sort-policies", tags=["views"])
router = APIRouter(prefix="/api/views", tags=["views"])


class PolicyIn(BaseModel):
    name: str = Field(min_length=1)
    config: SortPolicyConfig


class PolicyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    config: SortPolicyConfig | None = None


class PolicyOut(BaseModel):
    id: uuid.UUID
    name: str
    config: SortPolicyConfig
    # The scopes ("all" or a MEDIUM) this policy is the default of.
    default_for: list[str]


class DefaultIn(BaseModel):
    policy_id: uuid.UUID


class ViewIn(BaseModel):
    name: str = Field(min_length=1)
    medium: Medium | None = None
    layout: ViewLayout = ViewLayout.TABLE
    columns: list[str] = []
    filters: dict[str, Any] = {}
    policy_id: uuid.UUID | None = None  # None = the default policy of the view's medium


class ViewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    medium: Medium | None
    layout: ViewLayout
    columns: list[str]
    filters: dict[str, Any]
    policy_id: uuid.UUID | None


def _policy_out(policy: SortPolicy, defaults: dict[str, uuid.UUID]) -> PolicyOut:
    return PolicyOut(
        id=policy.id,
        name=policy.name,
        config=service.policy_config(policy),
        default_for=sorted(
            scope for scope, policy_id in defaults.items() if policy_id == policy.id
        ),
    )


def _policy_or_404(db: Db, policy_id: uuid.UUID) -> SortPolicy:
    policy = service.get_policy(db, policy_id)
    if policy is None:
        raise HTTPException(404, "sort policy not found")
    return policy


def _view_or_404(db: Db, view_id: uuid.UUID) -> View:
    view = service.get_view(db, view_id)
    if view is None:
        raise HTTPException(404, "view not found")
    return view


@policy_router.get("")
def list_policies(db: Db) -> list[PolicyOut]:
    defaults = service.policy_defaults(db)
    return [_policy_out(policy, defaults) for policy in service.list_policies(db)]


@policy_router.post("", status_code=201)
def create_policy(body: PolicyIn, db: Db) -> PolicyOut:
    try:
        policy = service.create_policy(db, body.name, body.config)
    except service.DuplicateNameError as error:
        raise HTTPException(409, str(error)) from error
    return _policy_out(policy, {})


@policy_router.get("/defaults")
def get_defaults(db: Db) -> dict[str, uuid.UUID]:
    """Scope ("all" or a MEDIUM) → its default policy id."""
    return service.policy_defaults(db)


@policy_router.put("/defaults/{scope}")
def set_default(scope: PolicyScope, body: DefaultIn, db: Db) -> dict[str, uuid.UUID]:
    service.set_default(db, scope, _policy_or_404(db, body.policy_id))
    return service.policy_defaults(db)


@policy_router.get("/{policy_id}")
def get_policy(policy_id: uuid.UUID, db: Db) -> PolicyOut:
    return _policy_out(_policy_or_404(db, policy_id), service.policy_defaults(db))


@policy_router.patch("/{policy_id}")
def update_policy(policy_id: uuid.UUID, body: PolicyPatch, db: Db) -> PolicyOut:
    policy = _policy_or_404(db, policy_id)
    try:
        service.update_policy(db, policy, name=body.name, config=body.config)
    except service.DuplicateNameError as error:
        raise HTTPException(409, str(error)) from error
    return _policy_out(policy, service.policy_defaults(db))


@policy_router.delete("/{policy_id}", status_code=204)
def delete_policy(policy_id: uuid.UUID, db: Db) -> Response:
    try:
        service.delete_policy(db, _policy_or_404(db, policy_id))
    except service.PolicyInUseError as error:
        raise HTTPException(409, str(error)) from error
    return Response(status_code=204)


@router.get("")
def list_views(db: Db, medium: Medium | None = None) -> list[ViewOut]:
    return [ViewOut.model_validate(view) for view in service.list_views(db, medium)]


def _save(db: Db, view: View | None, body: ViewIn) -> ViewOut:
    try:
        saved = service.save_view(db, view, **body.model_dump())
    except service.DuplicateNameError as error:
        raise HTTPException(409, str(error)) from error
    except LookupError as error:
        raise HTTPException(422, str(error)) from error
    return ViewOut.model_validate(saved)


@router.post("", status_code=201)
def create_view(body: ViewIn, db: Db) -> ViewOut:
    return _save(db, None, body)


@router.get("/{view_id}")
def get_view(view_id: uuid.UUID, db: Db) -> ViewOut:
    return ViewOut.model_validate(_view_or_404(db, view_id))


@router.put("/{view_id}")
def replace_view(view_id: uuid.UUID, body: ViewIn, db: Db) -> ViewOut:
    return _save(db, _view_or_404(db, view_id), body)


@router.delete("/{view_id}", status_code=204)
def delete_view(view_id: uuid.UUID, db: Db) -> Response:
    service.delete_view(db, _view_or_404(db, view_id))
    return Response(status_code=204)
