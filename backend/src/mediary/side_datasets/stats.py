"""SIDE DATASET statistics (README §10): every number of the boss panel, pure.

Ports the formulas of the boss spreadsheet (sheets `Obliczenia`, `Statystyki`, `Progresja`,
`FS Bosses - Panel`, `FS Bosses - Explorer`) one to one:

- An item is *rated* when its rating is at least `min_valid_rating` (0 = not rated).
- Positions run over rated items in PLAY ORDER: (k - 1) / (n - 1), or ½ when n = 1. They are
  computed in the whole subject, within the item's group, and among base-source items only.
- Standard deviation is the sample one (`STDEV`), quartiles use the inclusive method
  (`QUARTILE`), SE = SD / √n. "Within the margin" = a difference below
  `margin_factor` x √(SE₁² + SE₂²).
- DICTIONARY groups and sources keep their labels; their order gives the roles: the first group
  is "Main", the second "Optional"; the first source is the base game, the second the DLC.
  A category missing from the DICTIONARY has no group and no source ("?").
"""

import math
import statistics
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from mediary.side_datasets.parameters import DatasetParameters, StatsSettings

ALL = "all"  # the perspective key for every rated item (the sheet's "Wszyscy")
GROUP_PREFIX = "group:"


# --- input ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class StatsItem:
    id: uuid.UUID
    name: str
    category: str
    rating: int


@dataclass(frozen=True)
class StatsSubject:
    id: uuid.UUID
    label: str
    short_label: str
    items: tuple[StatsItem, ...]  # in PLAY ORDER


@dataclass(frozen=True)
class StatsCategory:
    category: str
    group: str
    source: str


@dataclass(frozen=True)
class StatsInput:
    subjects: tuple[StatsSubject, ...]  # in display order
    dictionary: tuple[StatsCategory, ...]  # in DICTIONARY order
    parameters: DatasetParameters
    rating_min: int
    rating_max: int
    settings: StatsSettings


# --- output ---------------------------------------------------------------------------------


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


class SidePerspective(_Out):
    key: str  # "all" or "group:<group label>"
    group: str | None  # None = every rated item


class SideSubjectRef(_Out):
    id: uuid.UUID
    label: str
    short_label: str
    has_items: bool  # the sheet's "has rows": charts leave out subjects without items


class SideSummaryStats(_Out):
    n: int
    mean: float | None
    median: float | None
    q1: float | None
    q3: float | None
    sd: float | None  # n ≥ 2
    se: float | None
    min: float | None
    max: float | None
    share_top: float | None
    share_bottom: float | None
    ci_low: float | None  # mean - margin_factor x SE
    ci_high: float | None
    meets_threshold: bool  # n ≥ small_sample_n: counted in the rankings
    small_sample: bool  # 0 < n < small_sample_n: the "*"
    near_highest: bool  # within the margin of the highest mean (the highest itself included)
    near_lowest: bool
    distribution: list[int]  # count per rating value, in `rating_values` order


class SideSubjectStats(_Out):
    subject_id: uuid.UUID
    stats: SideSummaryStats


class SidePerspectiveStats(_Out):
    perspective: SidePerspective
    rows: list[SideSubjectStats]
    highest: float | None  # the highest mean among subjects with n ≥ the threshold
    highest_se: float | None
    lowest: float | None
    lowest_se: float | None


class SideGroupComparison(_Out):
    """First group (Main) - second group (Optional) in one subject."""

    subject_id: uuid.UUID
    n_first: int
    n_second: int
    mean_first: float | None
    mean_second: float | None
    difference: float | None
    margin: float | None  # margin_factor x √(SE₁² + SE₂²)
    clear: bool | None  # |difference| > margin
    small_sample: bool


class SideSourceComparison(_Out):
    """Second source (DLC) - first source (base game), every rated item of one subject."""

    subject_id: uuid.UUID
    n_base: int
    n_dlc: int
    mean_base: float | None
    mean_dlc: float | None
    difference: float | None
    margin: float | None
    clear: bool | None
    small_sample: bool


class SideTrendFit(_Out):
    n: int
    slope: float | None  # rating change from position 0 to 1; n ≥ min_trend_items
    r: float | None  # correlation; None when a side doesn't vary


class SideSubjectTrends(_Out):
    subject_id: uuid.UUID
    all: SideTrendFit  # every rated item by position in the whole subject
    base: SideTrendFit  # base-source items by position among them ("without DLC")
    groups: dict[str, SideTrendFit]  # per group, by position within the group


class SideProgressionLine(_Out):
    subject_id: uuid.UUID
    n: int
    enough: bool  # n ≥ small_sample_n: the line is drawn
    means: list[float | None]  # per position; None = not enough items in the window
    counts: list[int]  # rated items in each window


class SideProgressionSeries(_Out):
    perspective: SidePerspective
    positions: list[float]
    lines: list[SideProgressionLine]


class SideQualityChecks(_Out):
    unknown_category_items: int
    unknown_categories: list[str]
    unrated_items: int
    rated_items: int
    empty_subjects: int


class SideRanking(_Out):
    subject_ids: list[uuid.UUID]  # every subject with the top value (ties)
    value: float
    within_margin: list[uuid.UUID]  # other subjects within the margin (means only)


class SidePerspectiveQuestions(_Out):
    perspective: SidePerspective
    highest_mean: SideRanking | None  # None = no subject with n ≥ the threshold
    lowest_mean: SideRanking | None
    most_consistent: SideRanking | None  # the smallest SD
    most_variable: SideRanking | None
    biggest_increase: SideRanking | None  # the largest trend slope
    biggest_increase_without_dlc: SideRanking | None  # the "all" perspective only
    excluded: list[uuid.UUID]  # rated, but n < the threshold


class SideCountSummary(_Out):
    compared: int  # subjects where the difference exists
    higher: int  # difference > 0
    clearly_higher: int  # difference > 0 and beyond the margin


class SideQuestions(_Out):
    perspectives: list[SidePerspectiveQuestions]
    first_group_higher: SideCountSummary  # "Are Main bosses rated higher than Optional ones?"
    dlc_higher: SideCountSummary  # "Is DLC rated differently from the base game?"
    rising: SideCountSummary  # slope > 0 ("all"); clearly_higher is unused (0)
    rising_without_dlc: SideCountSummary


class SideDatasetStats(_Out):
    rating_values: list[int]
    groups: list[str]  # DICTIONARY order: first = Main, second = Optional
    sources: list[str]  # first = base game, second = DLC
    parameters: DatasetParameters
    subjects: list[SideSubjectRef]
    perspectives: list[SidePerspectiveStats]
    group_comparison: list[SideGroupComparison]
    source_comparison: list[SideSourceComparison]
    trends: list[SideSubjectTrends]
    progression: list[SideProgressionSeries]
    quality: SideQualityChecks
    questions: SideQuestions


class SideExplorerPoint(_Out):
    item_id: uuid.UUID
    name: str
    category: str
    rating: int
    number: int  # 1-based, among the shown items
    number_in_subject: int  # 1-based, among every rated item of the subject
    moving_average: float


class SideExplorer(_Out):
    subject_id: uuid.UUID
    perspective: SidePerspective
    points: list[SideExplorerPoint]


class UnknownPerspectiveError(ValueError):
    """The perspective key names no group of the dataset."""


# --- maths ----------------------------------------------------------------------------------


def quartile(values: Sequence[float], q: int) -> float:
    """`QUARTILE` / `QUARTILE.INC`: linear interpolation at (n - 1) x q / 4."""
    ordered = sorted(values)
    h = (len(ordered) - 1) * q / 4
    low = math.floor(h)
    if low + 1 >= len(ordered):
        return float(ordered[low])
    return ordered[low] + (h - low) * (ordered[low + 1] - ordered[low])


def slope(ys: Sequence[float], xs: Sequence[float]) -> float | None:
    """`SLOPE(ys, xs)`: least-squares slope; None when xs don't vary."""
    if len(xs) < 2:
        return None
    mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx == 0:
        return None
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / sxx


def correlation(ys: Sequence[float], xs: Sequence[float]) -> float | None:
    """`CORREL`: Pearson's r; None when either side doesn't vary."""
    if len(xs) < 2:
        return None
    mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mean_x) ** 2 for x in xs)
    syy = sum((y - mean_y) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    return sxy / math.sqrt(sxx * syy)


def position(rank: int, count: int) -> float:
    """The sheet's 0-1 position of the rank-th (1-based) of `count` items."""
    return 0.5 if count == 1 else (rank - 1) / (count - 1)


def moving_averages(values: Sequence[float], half_window: int) -> list[float]:
    """Mean of each value with up to `half_window` neighbours per side (clipped at the ends)."""
    last = len(values) - 1
    return [
        statistics.fmean(values[max(0, i - half_window) : min(last, i + half_window) + 1])
        for i in range(len(values))
    ]


def _combined_margin(factor: float, first: float | None, second: float | None) -> float:
    return factor * math.sqrt((first or 0.0) ** 2 + (second or 0.0) ** 2)


# --- derived items (the sheet's `Obliczenia`) -----------------------------------------------


@dataclass(frozen=True)
class _Rated:
    item: StatsItem
    group: str | None
    source: str | None
    number: int  # 1-based among rated items of the subject
    pos_all: float
    pos_group: float | None
    pos_base: float | None


@dataclass(frozen=True)
class _Context:
    data: StatsInput
    groups: list[str]
    sources: list[str]
    rated: dict[uuid.UUID, list[_Rated]]  # per subject, in PLAY ORDER
    rating_values: list[int]

    @property
    def threshold(self) -> int:
        return self.data.parameters.small_sample_n

    @property
    def factor(self) -> float:
        return self.data.settings.margin_factor

    @property
    def base(self) -> str | None:
        return self.sources[0] if self.sources else None

    @property
    def dlc(self) -> str | None:
        return self.sources[1] if len(self.sources) > 1 else None


def _distinct(values: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _rank_positions(items: Sequence[StatsItem]) -> list[float]:
    return [position(rank, len(items)) for rank in range(1, len(items) + 1)]


def _derive(subject: StatsSubject, data: StatsInput, base: str | None) -> list[_Rated]:
    lookup = {row.category: row for row in data.dictionary}
    rated = [item for item in subject.items if item.rating >= data.parameters.min_valid_rating]

    def group_of(item: StatsItem) -> str | None:
        row = lookup.get(item.category)
        return row.group if row else None

    def source_of(item: StatsItem) -> str | None:
        row = lookup.get(item.category)
        return row.source if row else None

    pos_group: dict[uuid.UUID, float] = {}
    for group in _distinct([g for item in rated if (g := group_of(item)) is not None]):
        members = [item for item in rated if group_of(item) == group]
        pos_group.update(zip((m.id for m in members), _rank_positions(members), strict=True))
    base_items = [item for item in rated if base is not None and source_of(item) == base]
    pos_base = dict(zip((m.id for m in base_items), _rank_positions(base_items), strict=True))

    return [
        _Rated(
            item=item,
            group=group_of(item),
            source=source_of(item),
            number=number,
            pos_all=pos_all,
            pos_group=pos_group.get(item.id),
            pos_base=pos_base.get(item.id),
        )
        for number, (item, pos_all) in enumerate(
            zip(rated, _rank_positions(rated), strict=True), start=1
        )
    ]


def _context(data: StatsInput) -> _Context:
    groups = _distinct([row.group for row in data.dictionary])
    sources = _distinct([row.source for row in data.dictionary])
    base = sources[0] if sources else None
    low = max(data.rating_min, data.parameters.min_valid_rating)
    return _Context(
        data=data,
        groups=groups,
        sources=sources,
        rated={subject.id: _derive(subject, data, base) for subject in data.subjects},
        rating_values=list(range(low, data.rating_max + 1)),
    )


def perspectives_of(groups: Sequence[str]) -> list[SidePerspective]:
    return [SidePerspective(key=GROUP_PREFIX + g, group=g) for g in groups] + [
        SidePerspective(key=ALL, group=None)
    ]


def _members(rated: Sequence[_Rated], perspective: SidePerspective) -> list[_Rated]:
    if perspective.group is None:
        return list(rated)
    return [r for r in rated if r.group == perspective.group]


# --- statistics table (`Statystyki` rows 3-48) ----------------------------------------------


def _summary(ctx: _Context, values: Sequence[float]) -> SideSummaryStats:
    """Every column except the "near highest / lowest" flags (set afterwards)."""
    n = len(values)
    settings = ctx.data.settings
    if n == 0:
        return SideSummaryStats(
            n=0, mean=None, median=None, q1=None, q3=None, sd=None, se=None, min=None,
            max=None, share_top=None, share_bottom=None, ci_low=None, ci_high=None,
            meets_threshold=False, small_sample=False, near_highest=False, near_lowest=False,
            distribution=[0] * len(ctx.rating_values),
        )  # fmt: skip
    mean = statistics.fmean(values)
    sd = statistics.stdev(values) if n >= 2 else None
    se = sd / math.sqrt(n) if sd is not None else None
    top_min = ctx.data.rating_max - settings.top_ratings + 1
    bottom_max = ctx.rating_values[0] + settings.bottom_ratings - 1 if ctx.rating_values else 0
    return SideSummaryStats(
        n=n,
        mean=mean,
        median=statistics.median(values),
        q1=quartile(values, 1),
        q3=quartile(values, 3),
        sd=sd,
        se=se,
        min=min(values),
        max=max(values),
        share_top=sum(v >= top_min for v in values) / n,
        share_bottom=sum(v <= bottom_max for v in values) / n,
        ci_low=mean - ctx.factor * se if se is not None else None,
        ci_high=mean + ctx.factor * se if se is not None else None,
        meets_threshold=n >= ctx.threshold,
        small_sample=n < ctx.threshold,
        near_highest=False,
        near_lowest=False,
        distribution=[sum(v == value for v in values) for value in ctx.rating_values],
    )


def _perspective_stats(ctx: _Context, perspective: SidePerspective) -> SidePerspectiveStats:
    summaries = [
        _summary(ctx, [r.item.rating for r in _members(ctx.rated[s.id], perspective)])
        for s in ctx.data.subjects
    ]
    ranked = [s for s in summaries if s.meets_threshold and s.mean is not None]
    best = max(ranked, key=lambda s: s.mean or 0.0, default=None)
    worst = min(ranked, key=lambda s: s.mean or 0.0, default=None)
    rows: list[SideSubjectStats] = []
    for subject, summary in zip(ctx.data.subjects, summaries, strict=True):
        near_highest = near_lowest = False
        if summary.meets_threshold and summary.mean is not None:
            if best is not None and best.mean is not None:
                margin = _combined_margin(ctx.factor, summary.se, best.se)
                near_highest = best.mean - summary.mean < margin
            if worst is not None and worst.mean is not None:
                margin = _combined_margin(ctx.factor, summary.se, worst.se)
                near_lowest = summary.mean - worst.mean < margin
        stats = summary.model_copy(
            update={"near_highest": near_highest, "near_lowest": near_lowest}
        )
        rows.append(SideSubjectStats(subject_id=subject.id, stats=stats))
    return SidePerspectiveStats(
        perspective=perspective,
        rows=rows,
        highest=best.mean if best else None,
        highest_se=best.se if best else None,
        lowest=worst.mean if worst else None,
        lowest_se=worst.se if worst else None,
    )


# --- comparisons and trends (`Statystyki` rows 65-104) --------------------------------------


def _group_comparison(
    ctx: _Context, tables: dict[str, SidePerspectiveStats]
) -> list[SideGroupComparison]:
    if len(ctx.groups) < 2:
        return []
    first = tables[GROUP_PREFIX + ctx.groups[0]].rows
    second = tables[GROUP_PREFIX + ctx.groups[1]].rows
    result: list[SideGroupComparison] = []
    for a, b in zip(first, second, strict=True):
        x, y = a.stats, b.stats
        difference = x.mean - y.mean if x.mean is not None and y.mean is not None else None
        margin = (
            _combined_margin(ctx.factor, x.se, y.se)
            if x.se is not None and y.se is not None
            else None
        )
        result.append(
            SideGroupComparison(
                subject_id=a.subject_id,
                n_first=x.n,
                n_second=y.n,
                mean_first=x.mean,
                mean_second=y.mean,
                difference=difference,
                margin=margin,
                clear=abs(difference) > margin
                if difference is not None and margin is not None
                else None,
                small_sample=x.n > 0 and y.n > 0 and min(x.n, y.n) < ctx.threshold,
            )
        )
    return result


def _source_comparison(ctx: _Context) -> list[SideSourceComparison]:
    if ctx.dlc is None:
        return []
    result: list[SideSourceComparison] = []
    for subject in ctx.data.subjects:
        rated = ctx.rated[subject.id]
        base = [float(r.item.rating) for r in rated if r.source == ctx.base]
        dlc = [float(r.item.rating) for r in rated if r.source == ctx.dlc]
        mean_base = statistics.fmean(base) if base else None
        mean_dlc = statistics.fmean(dlc) if dlc else None
        difference = (
            mean_dlc - mean_base if mean_base is not None and mean_dlc is not None else None
        )
        margin = (
            ctx.factor
            * math.sqrt(
                statistics.stdev(base) ** 2 / len(base) + statistics.stdev(dlc) ** 2 / len(dlc)
            )
            if len(base) >= 2 and len(dlc) >= 2
            else None
        )
        result.append(
            SideSourceComparison(
                subject_id=subject.id,
                n_base=len(base),
                n_dlc=len(dlc),
                mean_base=mean_base,
                mean_dlc=mean_dlc,
                difference=difference,
                margin=margin,
                clear=abs(difference) > margin
                if difference is not None and margin is not None
                else None,
                small_sample=len(base) > 0
                and len(dlc) > 0
                and min(len(base), len(dlc)) < ctx.threshold,
            )
        )
    return result


def _fit(ctx: _Context, points: Sequence[tuple[float, float]]) -> SideTrendFit:
    """`points` = (rating, position)."""
    n = len(points)
    if n < ctx.data.settings.min_trend_items:
        return SideTrendFit(n=n, slope=None, r=None)
    ys = [p[0] for p in points]
    xs = [p[1] for p in points]
    return SideTrendFit(n=n, slope=slope(ys, xs), r=correlation(ys, xs))


def _trends(ctx: _Context) -> list[SideSubjectTrends]:
    result: list[SideSubjectTrends] = []
    for subject in ctx.data.subjects:
        rated = ctx.rated[subject.id]
        groups = {
            group: _fit(
                ctx,
                [
                    (r.item.rating, r.pos_group)
                    for r in rated
                    if r.group == group and r.pos_group is not None
                ],
            )
            for group in ctx.groups
        }
        result.append(
            SideSubjectTrends(
                subject_id=subject.id,
                all=_fit(ctx, [(r.item.rating, r.pos_all) for r in rated]),
                base=_fit(
                    ctx, [(r.item.rating, r.pos_base) for r in rated if r.pos_base is not None]
                ),
                groups=groups,
            )
        )
    return result


# --- windowed progression (`Progresja`) -----------------------------------------------------


def progression_positions(steps: int) -> list[float]:
    return [round(step / steps, 2) for step in range(steps + 1)]


def _progression(ctx: _Context, perspective: SidePerspective) -> SideProgressionSeries:
    params = ctx.data.parameters
    positions = progression_positions(ctx.data.settings.progression_steps)
    lines: list[SideProgressionLine] = []
    for subject in ctx.data.subjects:
        members = _members(ctx.rated[subject.id], perspective)
        points = [
            (r.item.rating, r.pos_all if perspective.group is None else r.pos_group)
            for r in members
        ]
        enough = len(points) >= params.small_sample_n
        means: list[float | None] = []
        counts: list[int] = []
        for x in positions:
            low = round(x - params.window_half_width, 4)
            high = round(x + params.window_half_width, 4)
            window = [rating for rating, pos in points if pos is not None and low <= pos <= high]
            counts.append(len(window))
            shown = enough and len(window) >= params.min_items_per_window
            means.append(statistics.fmean(window) if shown else None)
        lines.append(
            SideProgressionLine(
                subject_id=subject.id, n=len(points), enough=enough, means=means, counts=counts
            )
        )
    return SideProgressionSeries(perspective=perspective, positions=positions, lines=lines)


# --- quality checks and the question table (`FS Bosses - Panel`) ----------------------------


def _quality(ctx: _Context) -> SideQualityChecks:
    known = {row.category for row in ctx.data.dictionary}
    items = [item for subject in ctx.data.subjects for item in subject.items]
    unknown = [item.category for item in items if item.category not in known]
    rated = sum(len(rated) for rated in ctx.rated.values())
    return SideQualityChecks(
        unknown_category_items=len(unknown),
        unknown_categories=_distinct(unknown),
        unrated_items=len(items) - rated,
        rated_items=rated,
        empty_subjects=sum(not subject.items for subject in ctx.data.subjects),
    )


def _ranking(
    candidates: Sequence[tuple[uuid.UUID, float]],
    pick: Callable[[list[float]], float],
    within: Sequence[uuid.UUID] = (),
) -> SideRanking | None:
    if not candidates:
        return None
    value = pick([v for _, v in candidates])
    top = [subject_id for subject_id, v in candidates if v == value]
    return SideRanking(
        subject_ids=top,
        value=value,
        within_margin=[subject_id for subject_id in within if subject_id not in top],
    )


def _slope_ranking(
    ctx: _Context,
    trends: Sequence[SideSubjectTrends],
    fit: Callable[[SideSubjectTrends], SideTrendFit],
) -> SideRanking | None:
    candidates = [
        (t.subject_id, f.slope)
        for t in trends
        if (f := fit(t)).slope is not None and f.n >= ctx.threshold
    ]
    return _ranking(candidates, max)


def _perspective_questions(
    ctx: _Context, table: SidePerspectiveStats, trends: Sequence[SideSubjectTrends]
) -> SidePerspectiveQuestions:
    perspective = table.perspective
    ranked = [row for row in table.rows if row.stats.meets_threshold]
    means = [(row.subject_id, row.stats.mean) for row in ranked if row.stats.mean is not None]
    sds = [(row.subject_id, row.stats.sd) for row in ranked if row.stats.sd is not None]

    def fit(t: SideSubjectTrends) -> SideTrendFit:
        if perspective.group is None:
            return t.all
        return t.groups.get(perspective.group, SideTrendFit(n=0, slope=None, r=None))

    return SidePerspectiveQuestions(
        perspective=perspective,
        highest_mean=_ranking(
            means, max, [row.subject_id for row in ranked if row.stats.near_highest]
        ),
        lowest_mean=_ranking(
            means, min, [row.subject_id for row in ranked if row.stats.near_lowest]
        ),
        most_consistent=_ranking(sds, min),
        most_variable=_ranking(sds, max),
        biggest_increase=_slope_ranking(ctx, trends, fit),
        biggest_increase_without_dlc=(
            _slope_ranking(ctx, trends, lambda t: t.base) if perspective.group is None else None
        ),
        excluded=[
            row.subject_id
            for row in table.rows
            if row.stats.n > 0 and not row.stats.meets_threshold
        ],
    )


def _count_summary(pairs: Sequence[tuple[float | None, bool | None]]) -> SideCountSummary:
    present = [(value, clear) for value, clear in pairs if value is not None]
    return SideCountSummary(
        compared=len(present),
        higher=sum(value > 0 for value, _ in present),
        clearly_higher=sum(value > 0 and clear is True for value, clear in present),
    )


def _questions(
    ctx: _Context,
    tables: Sequence[SidePerspectiveStats],
    groups: Sequence[SideGroupComparison],
    sources: Sequence[SideSourceComparison],
    trends: Sequence[SideSubjectTrends],
) -> SideQuestions:
    return SideQuestions(
        perspectives=[_perspective_questions(ctx, table, trends) for table in tables],
        first_group_higher=_count_summary([(g.difference, g.clear) for g in groups]),
        dlc_higher=_count_summary([(s.difference, s.clear) for s in sources]),
        rising=_count_summary([(t.all.slope, None) for t in trends]),
        rising_without_dlc=_count_summary([(t.base.slope, None) for t in trends]),
    )


# --- entry points ---------------------------------------------------------------------------


def compute_stats(data: StatsInput) -> SideDatasetStats:
    """Every table and chart series of the panel."""
    ctx = _context(data)
    perspectives = perspectives_of(ctx.groups)
    tables = [_perspective_stats(ctx, p) for p in perspectives]
    by_key = {table.perspective.key: table for table in tables}
    groups = _group_comparison(ctx, by_key)
    sources = _source_comparison(ctx)
    trends = _trends(ctx)
    return SideDatasetStats(
        rating_values=ctx.rating_values,
        groups=ctx.groups,
        sources=ctx.sources,
        parameters=data.parameters,
        subjects=[
            SideSubjectRef(
                id=s.id, label=s.label, short_label=s.short_label, has_items=bool(s.items)
            )
            for s in data.subjects
        ],
        perspectives=tables,
        group_comparison=groups,
        source_comparison=sources,
        trends=trends,
        progression=[_progression(ctx, p) for p in perspectives],
        quality=_quality(ctx),
        questions=_questions(ctx, tables, groups, sources, trends),
    )


def find_perspective(data: StatsInput, key: str) -> SidePerspective:
    groups = _distinct([row.group for row in data.dictionary])
    for perspective in perspectives_of(groups):
        if perspective.key == key:
            return perspective
    raise UnknownPerspectiveError(f"unknown perspective {key!r}")


def explore(data: StatsInput, subject_id: uuid.UUID, key: str = ALL) -> SideExplorer:
    """One subject's rated items in PLAY ORDER (optionally one group) + the moving average.

    Raises `KeyError` for an unknown subject and `UnknownPerspectiveError` for a bad key.
    """
    perspective = find_perspective(data, key)
    ctx = _context(data)
    members = _members(ctx.rated[subject_id], perspective)
    averages = moving_averages(
        [float(r.item.rating) for r in members], data.parameters.moving_average_half_window
    )
    return SideExplorer(
        subject_id=subject_id,
        perspective=perspective,
        points=[
            SideExplorerPoint(
                item_id=r.item.id,
                name=r.item.name,
                category=r.item.category,
                rating=r.item.rating,
                number=number,
                number_in_subject=r.number,
                moving_average=average,
            )
            for number, (r, average) in enumerate(zip(members, averages, strict=True), start=1)
        ],
    )
