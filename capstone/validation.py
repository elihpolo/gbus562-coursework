"""Data validation for BusinessIQ AI datasets.

validate(frame, numeric_present) takes the parsed frame built by data_loader (one row per source row) and
returns (clean_frame, issues). It never fixes or invents values: problems are reported as Issues, and rows
that cannot be trusted (conflicting duplicates) are excluded rather than guessed at.

Severities:
  error    something is wrong with the data; the affected values/rows are not used
  warning  usable, but results may be limited or misleading
  info     for awareness (for example an optional field that was not provided)
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

import schema

ERROR, WARNING, INFO = "error", "warning", "info"

# Codes that make the whole dataset unusable (see Dataset.usable).
BLOCKING_CODES = frozenset({"missing_required_column", "no_numeric_fields", "no_valid_rows", "mixed_periods"})

DENOMINATOR_FIELDS = ("revenue", "headcount", "labor_hours", "units_output", "customers", "capacity",
                      "budget_revenue", "budget_expenses")


@dataclass(frozen=True)
class Issue:
    severity: str
    code: str
    message: str
    rows: tuple[int, ...] = ()          # spreadsheet/CSV row numbers (header is row 1)
    field: str | None = None

    def __str__(self) -> str:
        where = f" (row{'s' if len(self.rows) > 1 else ''} {_rows(self.rows)})" if self.rows else ""
        return f"[{self.severity.upper()}] {self.message}{where}"


def _rows(rows: tuple[int, ...], limit: int = 6) -> str:
    shown = ", ".join(str(r) for r in rows[:limit])
    return shown + (f", +{len(rows) - limit} more" if len(rows) > limit else "")


def _same_values(a: pd.Series, b: pd.Series, numeric: list[str]) -> bool:
    for col in numeric:
        x, y = a[col], b[col]
        if pd.isna(x) and pd.isna(y):
            continue
        if pd.isna(x) or pd.isna(y) or abs(x - y) > 1e-9:
            return False
    return True


def resolve_duplicates(frame: pd.DataFrame, numeric: list[str]) -> tuple[pd.DataFrame, list[Issue]]:
    issues: list[Issue] = []
    drop: list[int] = []
    for (entity, period), group in frame.groupby(["entity", "period"], sort=False):
        if len(group) < 2:
            continue
        first = group.iloc[0]
        rows = tuple(int(r) for r in group["row"])
        if all(_same_values(first, group.iloc[i], numeric) for i in range(1, len(group))):
            drop += list(group.index[1:])
            issues.append(Issue(WARNING, "duplicate_exact",
                                f"Exact duplicate records for {entity} / {period}; kept the first, removed the rest",
                                rows))
        else:
            drop += list(group.index)
            issues.append(Issue(ERROR, "duplicate_conflict",
                                f"Conflicting duplicate records for {entity} / {period}; all of them were excluded "
                                "because the correct values cannot be determined", rows))
    return frame.drop(index=drop), issues


def validate(frame: pd.DataFrame, numeric_present: list[str]) -> tuple[pd.DataFrame, list[Issue]]:
    issues: list[Issue] = []
    frame, dup_issues = resolve_duplicates(frame, numeric_present)
    issues += dup_issues

    if frame.empty:
        issues.append(Issue(ERROR, "no_valid_rows", "No valid data rows remain after validation"))
        return frame, issues

    # Inconsistent reporting periods: mixed granularity cannot be compared.
    grans = sorted(frame["granularity"].unique())
    if len(grans) > 1:
        issues.append(Issue(ERROR, "mixed_periods",
                            "Mixed reporting periods (" + ", ".join(grans) + "); monthly, quarterly and annual "
                            "rows cannot be compared. Provide one period type per file"))
    else:
        # Gaps within each entity, and entities covering different periods.
        coverage: dict[str, set[str]] = {}
        for entity, g in frame.groupby("entity", sort=False):
            ordered = g.sort_values("ordinal")
            coverage[entity] = set(ordered["period"])
            have = set(ordered["ordinal"])
            missing = [o for o in range(min(have), max(have) + 1) if o not in have]
            if missing:
                labels = _period_labels(grans[0], missing)
                issues.append(Issue(WARNING, "period_gap",
                                    f"{entity}: missing periods between {ordered['period'].iloc[0]} and "
                                    f"{ordered['period'].iloc[-1]}: {', '.join(labels[:8])}"
                                    f"{'...' if len(labels) > 8 else ''}. Period-over-period changes are only "
                                    "calculated between consecutive periods"))
        if len(coverage) > 1 and len({frozenset(v) for v in coverage.values()}) > 1:
            issues.append(Issue(WARNING, "entity_coverage",
                                "Entities do not cover the same periods; consolidated (all-entity) figures only "
                                "use periods where every entity reported"))

    # Component costs larger than total expenses.
    comps = [c for c in ("cogs", "labor_cost") if c in numeric_present]
    if "expenses" in numeric_present and comps:
        bad = frame[frame["expenses"].notna() & (frame[comps].sum(axis=1, min_count=1) > frame["expenses"] + 0.005)]
        if not bad.empty:
            issues.append(Issue(WARNING, "components_exceed_expenses",
                                "cogs + labor_cost exceed total expenses; check that 'expenses' is the total "
                                "operating expense",
                                tuple(int(r) for r in bad["row"])))

    # Missing values in the columns that were provided.
    for field in numeric_present:
        n_missing = int(frame[field].isna().sum())
        if n_missing:
            rows = tuple(int(r) for r in frame.loc[frame[field].isna(), "row"])
            issues.append(Issue(WARNING, "missing_values",
                                f"'{field}' is blank, unavailable or invalid in {n_missing} of {len(frame)} rows; "
                                "metrics that need it are not calculated for those rows", rows, field))

    # Negative money (refunds, credits, adjustments) is allowed and used as given, but a person should confirm it.
    for field in schema.MONEY_FIELDS:
        if field in numeric_present:
            neg = frame[frame[field] < 0]
            if not neg.empty:
                issues.append(Issue(WARNING, "negative_money",
                                    f"'{field}' is negative in {len(neg)} row(s) (refunds, credits or adjustments?); "
                                    "used as given. Ratios over revenue are not calculated when revenue is negative",
                                    tuple(int(r) for r in neg["row"]), field))

    # Zero denominators.
    for field in DENOMINATOR_FIELDS:
        if field in numeric_present:
            zero = frame[frame[field] == 0]
            if not zero.empty:
                issues.append(Issue(WARNING, "zero_denominator",
                                    f"'{field}' is zero in {len(zero)} row(s); ratios that divide by it are "
                                    "undefined there and are not calculated",
                                    tuple(int(r) for r in zero["row"]), field))
    return frame.reset_index(drop=True), issues


def _period_labels(granularity: str, ordinals: list[int]) -> list[str]:
    out = []
    for o in ordinals:
        if granularity == "annual":
            out.append(str(o))
        elif granularity == "quarterly":
            out.append(f"{o // 4}-Q{o % 4 + 1}")
        else:
            out.append(f"{o // 12}-{o % 12 + 1:02d}")
    return out


def summarize(issues: list[Issue]) -> dict[str, int]:
    return {s: sum(1 for i in issues if i.severity == s) for s in (ERROR, WARNING, INFO)}
