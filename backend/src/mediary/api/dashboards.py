"""Preset DASHBOARD widget data and YEAR IN REVIEW (thin; logic in mediary.dashboards)."""

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from mediary.api.deps import Db
from mediary.api.entries import CoverUrlsOut, stars
from mediary.dashboards import queries, saved
from mediary.dashboards.facts import Facts, load_facts
from mediary.dashboards.models import Dashboard
from mediary.dashboards.queries import Item, PeriodMode, Scope, UnknownPeriodError
from mediary.dashboards.saved import WidgetConfig, WidgetKind
from mediary.dashboards.settings import load_dashboard_settings
from mediary.dashboards.year_in_review import year_in_review
from mediary.hall_of_fame import service as hof_service
from mediary.hall_of_fame.rules import is_over_cap
from mediary.library.enums import Medium, Status
from mediary.preferences.service import hof_caps, load_preferences, period_cap_for
from mediary.sorting.policy import HofTier

router = APIRouter(prefix="/api/dashboards", tags=["dashboards"])


class ItemOut(BaseModel):
    entry_id: uuid.UUID
    session_id: uuid.UUID | None  # set when the item is about one SESSION
    title: str
    release_year: int | None
    cover: CoverUrlsOut
    status: Status
    quality: float | None  # stars
    enjoyment: float | None
    unsplit: bool
    tier: HofTier | None  # 🏆 all_time / ❤️ period
    period_name: str | None  # the ❤️ list's PERIOD


class WidgetBase(BaseModel):
    medium: Medium
    platform_id: uuid.UUID | None = None
    period_mode: PeriodMode
    period: str | None  # the chosen PERIOD's name or release year; None = all


class CountRowOut(BaseModel):
    key: str  # a PERIOD id, a release year, "none" (no period) or "unknown" (no release year)
    label: str
    counts: dict[Status, int]
    total: int


class CountsOut(WidgetBase):
    kind: Literal["counts"] = "counts"
    rows: list[CountRowOut]
    backlog: int | None = None  # played mode, all periods: Backlog SESSIONS (they have none)


class BucketOut(BaseModel):
    stars: float
    quality: int
    enjoyment: int


class DistributionsOut(WidgetBase):
    kind: Literal["distributions"] = "distributions"
    buckets: list[BucketOut]  # 0.5 to 5 stars
    rated: int
    unsplit: int  # rated with one imported score copied into both ratings


class ScatterOut(WidgetBase):
    kind: Literal["scatter"] = "scatter"
    points: list[ItemOut]
    excluded_unsplit: int


class PeriodFavouritesOut(BaseModel):
    period_id: uuid.UUID
    period_name: str
    items: list[ItemOut]
    # My own lists only (None on a friend's dashboard): ❤️ rows on the PERIOD's list (not the
    # 🏆 entries shown with them), its cap, the played entries that set it (ADR-0020).
    used: int | None = None
    cap: int | None = None
    n: int | None = None
    over_cap: bool = False


@dataclass(frozen=True)
class PeriodCap:
    used: int
    cap: int
    n: int


class HallOfFameOut(WidgetBase):
    kind: Literal["hall-of-fame"] = "hall-of-fame"
    all_time: list[ItemOut]
    favourites: list[ItemOut]
    favourites_by_period: list[PeriodFavouritesOut]  # chronological, 🏆 counted where played


class YearTopOut(BaseModel):
    year: int
    items: list[ItemOut]


class TopByYearOut(WidgetBase):
    kind: Literal["top-by-year"] = "top-by-year"
    n: int
    quality_share: float  # s of the blend quality * s + enjoyment * (1 - s)
    years: list[YearTopOut]


QualityShare = Annotated[
    float | None,
    Query(
        ge=0,
        le=1,
        description="top-by-year: the quality share s of the ranking's blend "
        "quality * s + enjoyment * (1 - s); default from dashboards.toml",
    ),
]

WidgetOut = Annotated[
    CountsOut | DistributionsOut | ScatterOut | HallOfFameOut | TopByYearOut,
    Field(discriminator="kind"),
]


class PeriodInfoOut(BaseModel):
    id: uuid.UUID
    name: str
    start_date: date | None
    end_date: date | None


class HoursOut(BaseModel):
    total: float
    sessions: int  # sessions that gave hours (PROGRESS, or LENGTH when finished)
    unknown: int  # finished / dropped sessions without either


class YearInReviewOut(BaseModel):
    medium: Medium
    period: PeriodInfoOut
    counts: dict[Status, int]
    finished: list[ItemOut]
    hours: HoursOut
    favourites: list[ItemOut]
    best: list[ItemOut]
    worst: list[ItemOut]
    gaps: list[ItemOut]


def item_out(item: Item) -> ItemOut:
    return ItemOut(
        entry_id=item.entry_id,
        session_id=item.session_id,
        title=item.title,
        release_year=item.release_year,
        cover=CoverUrlsOut(
            thumb=item.cover.thumb, tile=item.cover.tile, generated=item.cover.generated
        ),
        status=item.status,
        quality=stars(item.quality),
        enjoyment=stars(item.enjoyment),
        unsplit=item.unsplit,
        tier=item.tier,
        period_name=item.period_name,
    )


def _items(items: tuple[Item, ...] | list[Item]) -> list[ItemOut]:
    return [item_out(item) for item in items]


def _scope(facts: Facts, mode: PeriodMode, period: str | None) -> Scope:
    try:
        return queries.resolve_scope(facts, mode, period)
    except UnknownPeriodError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


def _check_platform(db: Db, medium: Medium, platform_id: uuid.UUID) -> None:
    probe = WidgetConfig(kind=WidgetKind.COUNTS, medium=medium, platform_id=platform_id)
    try:
        saved.check_widget_platforms(db, [probe])
    except saved.WidgetPlatformError as error:
        raise HTTPException(422, str(error).removeprefix("widget 1: ")) from error


def period_caps(db: Db, medium: Medium) -> dict[uuid.UUID, PeriodCap]:
    """Each PERIOD's ❤️ count, cap and played entries (the whole library, not a PLATFORM's)."""
    caps = hof_caps(load_preferences(db), medium)
    played = hof_service.played_counts(db, medium)
    used = Counter(favourite.period_id for favourite in hof_service.period_items(db, medium))
    return {
        period_id: PeriodCap(used[period_id], period_cap_for(caps, count), count)
        for period_id in set(played) | set(used)
        for count in [played.get(period_id, 0)]
    }


def _period_group(
    group: queries.PeriodFavourites, caps: dict[uuid.UUID, PeriodCap] | None
) -> PeriodFavouritesOut:
    found = None if caps is None else caps.get(group.period_id)
    return PeriodFavouritesOut(
        period_id=group.period_id,
        period_name=group.period_name,
        items=_items(group.items),
        used=None if found is None else found.used,
        cap=None if found is None else found.cap,
        n=None if found is None else found.n,
        over_cap=found is not None and is_over_cap(found.used, found.cap),
    )


def _widget(
    kind: WidgetKind,
    facts: Facts,
    scope: Scope,
    base: WidgetBase,
    n: int,
    quality_share: float,
    caps: dict[uuid.UUID, PeriodCap] | None = None,
) -> WidgetOut:
    """`caps`: my own ❤️ caps per PERIOD for the hall-of-fame widget (None for a friend)."""
    common = base.model_dump()
    match kind:
        case WidgetKind.COUNTS:
            rows = [
                CountRowOut(key=r.key, label=r.label, counts=dict(r.counts), total=r.total)
                for r in queries.counts(facts, scope)
            ]
            return CountsOut(**common, rows=rows, backlog=queries.backlog_count(facts, scope))
        case WidgetKind.DISTRIBUTIONS:
            found = queries.distributions(facts, scope)
            buckets = [
                BucketOut(stars=b.rating / 2, quality=b.quality, enjoyment=b.enjoyment)
                for b in found.buckets
            ]
            return DistributionsOut(
                **common, buckets=buckets, rated=found.rated, unsplit=found.unsplit
            )
        case WidgetKind.SCATTER:
            plot = queries.scatter(facts, scope)
            return ScatterOut(
                **common, points=_items(plot.points), excluded_unsplit=plot.excluded_unsplit
            )
        case WidgetKind.HALL_OF_FAME:
            tables = queries.hof_tables(facts, scope)
            return HallOfFameOut(
                **common,
                all_time=_items(tables.all_time),
                favourites=_items(tables.favourites),
                favourites_by_period=[_period_group(group, caps) for group in tables.by_period],
            )
        case WidgetKind.TOP_BY_YEAR:
            years = [
                YearTopOut(year=top.year, items=_items(top.items))
                for top in queries.top_by_year(facts, scope, n, quality_share)
            ]
            return TopByYearOut(**common, n=n, quality_share=quality_share, years=years)


@router.get(
    "/widgets/{kind}",
    responses={404: {"description": "unknown period"}, 422: {"description": "bad period"}},
)
def get_widget(
    kind: WidgetKind,
    db: Db,
    medium: Medium = Medium.GAME,
    period_mode: PeriodMode = PeriodMode.PLAYED,
    period: Annotated[
        str | None,
        Query(description="played: a PERIOD id or name; release: a release year. None = all"),
    ] = None,
    n: Annotated[int | None, Query(ge=1, description="top-by-year: entries per year")] = None,
    quality_share: QualityShare = None,
    platform_id: Annotated[
        uuid.UUID | None,
        Query(
            description="only SESSIONS played on this PLATFORM, plus those with no PLATFORM of "
            "an ENTRY with a COPY on it"
        ),
    ] = None,
) -> WidgetOut:
    """One preset widget's data. `period_mode=played` counts played SESSIONS by the PERIOD they
    were played in (Backlog apart); `release` counts ENTRIES by their release year. With
    `platform_id`, the widget sees only the SESSIONS on that PLATFORM (stage 39)."""
    settings = load_dashboard_settings()
    if platform_id is not None:
        _check_platform(db, medium, platform_id)
    facts = load_facts(db, medium, platform_id)
    scope = _scope(facts, period_mode, period)
    base = WidgetBase(
        medium=medium, platform_id=platform_id, period_mode=period_mode, period=scope.label
    )
    caps = period_caps(db, medium) if kind is WidgetKind.HALL_OF_FAME else None
    share = settings.top_quality_share if quality_share is None else quality_share
    return _widget(
        kind, facts, scope, base, min(n or settings.top_n, settings.max_top_n), share, caps
    )


@router.get("/year-in-review/{period}", responses={404: {"description": "unknown period"}})
def get_year_in_review(period: str, db: Db, medium: Medium = Medium.GAME) -> YearInReviewOut:
    """YEAR IN REVIEW for a PERIOD (its id or name): what was finished, hours, favourites,
    best / worst rated, and the biggest quality-vs-enjoyment gaps."""
    settings = load_dashboard_settings().year_in_review
    facts = load_facts(db, medium)
    scope = _scope(facts, PeriodMode.PLAYED, period)
    if scope.period_id is None:  # pragma: no cover - a path parameter is never empty
        raise HTTPException(404, "no period")
    review = year_in_review(facts, scope.period_id, best=settings.best, gaps=settings.gaps)
    return YearInReviewOut(
        medium=medium,
        period=PeriodInfoOut(
            id=review.period.id,
            name=review.period.name,
            start_date=review.period.start_date,
            end_date=review.period.end_date,
        ),
        counts=dict(review.counts),
        finished=_items(review.finished),
        hours=HoursOut(
            total=review.hours.total, sessions=review.hours.sessions, unknown=review.hours.unknown
        ),
        favourites=_items(review.favourites),
        best=_items(review.best),
        worst=_items(review.worst),
        gaps=_items(review.gaps),
    )


# --- Named dashboards (stage 39) -------------------------------------------------------------


class DashboardIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    widgets: list[WidgetConfig] = Field(default=[], max_length=saved.MAX_WIDGETS)


class DashboardOut(BaseModel):
    id: uuid.UUID
    name: str
    position: int
    widgets: list[WidgetConfig]


def _dashboard_out(dashboard: Dashboard) -> DashboardOut:
    return DashboardOut(
        id=dashboard.id,
        name=dashboard.name,
        position=dashboard.position,
        widgets=saved.widgets_of(dashboard),
    )


def _dashboard_or_404(db: Db, dashboard_id: uuid.UUID) -> Dashboard:
    try:
        return saved.get_dashboard(db, dashboard_id)
    except saved.DashboardNotFoundError as error:
        raise HTTPException(404, str(error)) from error


def _save_errors(error: Exception) -> HTTPException:
    if isinstance(error, saved.DashboardNameTakenError):
        return HTTPException(409, str(error))
    return HTTPException(422, str(error))


@router.get("/saved")
def list_saved(db: Db) -> list[DashboardOut]:
    """Every named dashboard, in picker order."""
    return [_dashboard_out(d) for d in saved.list_dashboards(db)]


@router.post(
    "/saved",
    status_code=201,
    responses={409: {"description": "name taken"}, 422: {"description": "bad widget"}},
)
def create_saved(body: DashboardIn, db: Db) -> DashboardOut:
    try:
        dashboard = saved.create_dashboard(db, body.name, body.widgets)
    except (saved.DashboardNameTakenError, saved.WidgetPlatformError) as error:
        raise _save_errors(error) from error
    db.commit()
    return _dashboard_out(dashboard)


@router.get("/saved/{dashboard_id}", responses={404: {"description": "not found"}})
def get_saved(dashboard_id: uuid.UUID, db: Db) -> DashboardOut:
    return _dashboard_out(_dashboard_or_404(db, dashboard_id))


@router.put(
    "/saved/{dashboard_id}",
    responses={
        404: {"description": "not found"},
        409: {"description": "name taken"},
        422: {"description": "bad widget"},
    },
)
def put_saved(dashboard_id: uuid.UUID, body: DashboardIn, db: Db) -> DashboardOut:
    """Replace the name and the whole widget list (the editor saves everything at once)."""
    dashboard = _dashboard_or_404(db, dashboard_id)
    try:
        saved.update_dashboard(db, dashboard, body.name, body.widgets)
    except (saved.DashboardNameTakenError, saved.WidgetPlatformError) as error:
        raise _save_errors(error) from error
    db.commit()
    return _dashboard_out(dashboard)


@router.delete(
    "/saved/{dashboard_id}", status_code=204, responses={404: {"description": "not found"}}
)
def delete_saved(dashboard_id: uuid.UUID, db: Db) -> Response:
    saved.delete_dashboard(db, _dashboard_or_404(db, dashboard_id))
    db.commit()
    return Response(status_code=204)
