"""ImportReport: what an IMPORTER run did. Returned by the CLI and stored as a job result."""

from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from mediary.hall_of_fame.service import reconcile_period_favourites
from mediary.library.service import prune_empty_yearly_periods


class OverCapList(BaseModel):
    """A HALL OF FAME list the import left over its cap."""

    list_name: str
    count: int
    cap: int


class UnmatchedRow(BaseModel):
    """A source row that matched no WORK and was kept unmatched or sent to review."""

    row: str  # where it came from, e.g. "2025!A14" or a source ID
    title: str
    reason: str


class ImportReport(BaseModel):
    """Counts plus the things the user should look at. Built up while an import runs."""

    importer: str
    dry_run: bool = False
    read: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    warnings: list[str] = Field(default_factory=list)
    over_cap: list[OverCapList] = Field(default_factory=list)
    unmatched: list[UnmatchedRow] = Field(default_factory=list)
    # Importer-specific tallies (e.g. rows per sheet, merged works).
    counts: dict[str, int] = Field(default_factory=dict)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def count(self, name: str, amount: int = 1) -> None:
        self.counts[name] = self.counts.get(name, 0) + amount

    def add_over_cap(self, list_name: str, count: int, cap: int) -> None:
        self.over_cap.append(OverCapList(list_name=list_name, count=count, cap=cap))

    def add_unmatched(self, row: str, title: str, reason: str) -> None:
        self.unmatched.append(UnmatchedRow(row=row, title=title, reason=reason))

    def as_result(self) -> dict[str, Any]:
        """The JSON form used as a job result."""
        return self.model_dump(mode="json")

    def summary(self) -> str:
        prefix = "dry run: " if self.dry_run else ""
        return (
            f"{prefix}{self.importer}: read {self.read}, created {self.created}, "
            f"updated {self.updated}, skipped {self.skipped}, warnings {len(self.warnings)}, "
            f"over cap {len(self.over_cap)}, unmatched {len(self.unmatched)}"
        )


def reconcile_favourites(db: Session, report: ImportReport) -> None:
    """Run before an importer commits (or rolls back a dry run): a ❤️ whose SESSION the run
    moved to another PERIOD follows it or goes (ADR-0025), counted in the report. Then the
    yearly PERIODS nothing uses any more are deleted (README §5, stage 51)."""
    result = reconcile_period_favourites(db)
    if result.moved:
        report.count("period favourites moved", result.moved)
    if result.removed:
        report.count("period favourites removed", result.removed)
    pruned = prune_empty_yearly_periods(db)
    if pruned:
        report.count("empty yearly periods removed", pruned)
