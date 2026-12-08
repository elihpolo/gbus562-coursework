"""Entity and reporting-period filters. A filtered view is a new Dataset, so KPIs are simply recomputed on it."""

from __future__ import annotations

from dataclasses import replace

from data_loader import Dataset


def periods_of(ds: Dataset) -> list[str]:
    """Reporting periods in chronological order."""
    if ds.frame.empty:
        return []
    firsts = ds.frame.drop_duplicates("period").sort_values("ordinal")
    return list(firsts["period"])


def filter_dataset(ds: Dataset, entities: list[str] | None = None, period_from: str | None = None,
                   period_to: str | None = None) -> Dataset:
    """Rows for the chosen entities and the inclusive period range. None means no limit on that dimension.
    The data-quality issues of the full dataset are kept; the source label records the filter."""
    frame = ds.frame
    notes = []
    if entities is not None and set(entities) != set(ds.entities):
        frame = frame[frame["entity"].isin(entities)]
        notes.append("entities: " + ", ".join(entities))
    ordered = periods_of(ds)
    lo = ds.frame.loc[ds.frame["period"] == period_from, "ordinal"].min() if period_from in ordered else None
    hi = ds.frame.loc[ds.frame["period"] == period_to, "ordinal"].max() if period_to in ordered else None
    if lo is not None:
        frame = frame[frame["ordinal"] >= lo]
    if hi is not None:
        frame = frame[frame["ordinal"] <= hi]
    if lo is not None and hi is not None and (period_from != ordered[0] or period_to != ordered[-1]):
        notes.append(f"periods: {period_from} to {period_to}")
    elif (lo is not None and period_from != ordered[0]):
        notes.append(f"periods from {period_from}")
    elif (hi is not None and period_to != ordered[-1]):
        notes.append(f"periods to {period_to}")
    source = ds.source + (f" [filtered — {'; '.join(notes)}]" if notes else "")
    return replace(ds, frame=frame.reset_index(drop=True), source=source)


def describe_filters(ds: Dataset, view: Dataset) -> str:
    if view.frame.empty:
        return "No rows match the current filters."
    per = periods_of(view)
    return (f"{len(view.frame)} rows · {len(view.entities)} of {len(ds.entities)} entities · "
            f"{per[0]} to {per[-1]} ({len(per)} periods)")
