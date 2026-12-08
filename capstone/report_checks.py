"""Deterministic checks of a finished report against the verified KPIs (plain Python, no AI, no API calls).

The QA Reviewer is an AI and can still contradict a verified number. These checks look for three kinds of mistake that
a Phase 3 live run actually contained, and attach the result to the report as `validation`:

  budget_direction  (error)    a figure that is a verified budget variance is described with the opposite direction,
                               for example "-0.36%" expense variance (UNDER budget) written as "0.36% over budget".
  unsupported_yoy   (error)    "year-over-year" (or "annual growth", "compared with last year") is used although the
                               data has no calculated year-over-year figure.
  causal_claim      (warning)  a causal statement ("because", "due to", "explains", "main driver" ...) that is not
                               hedged as a hypothesis. Descriptive trends do not establish causes.

The checks are deliberately narrow so they rarely fire on correct text, and they never change the report's wording:
they only add notes. An error blocks Approve in the dashboard (Reject stays available); a warning is advice.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import kpis

ERROR, WARNING = "error", "warning"


@dataclass
class Issue:
    code: str
    severity: str
    message: str
    excerpt: str
    section: str


# ---------------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------------

def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z$(\"“])|\n+", str(text))
    return [p.strip() for p in parts if p and p.strip()]


def report_sections(report: dict) -> list[tuple[str, str]]:
    """(section label, text) for every piece of narrative in the report."""
    out: list[tuple[str, str]] = []
    if report.get("executive_summary"):
        out.append(("executive_summary", str(report["executive_summary"])))
    for key in ("findings", "recommendations", "limitations"):
        for i, item in enumerate(report.get(key) or [], 1):
            out.append((f"{key[:-1] if key.endswith('s') else key} {i}", str(item)))
    for i, c in enumerate(report.get("calculations") or [], 1):
        if isinstance(c, dict):
            out.append((f"calculation {i}", " ".join(str(c.get(k, "")) for k in ("metric", "inputs", "result"))))
    return out


def _short(text: str, n: int = 170) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 3].rstrip() + "..."


# ---------------------------------------------------------------------------------------------------------------
# 1. year-over-year
# ---------------------------------------------------------------------------------------------------------------

YOY_RE = re.compile(r"year[- ]over[- ]year|\byo\s?y\b|\by/y\b|annual(?:ized)?\s+growth|"
                    r"(?:compared\s+(?:with|to)|versus|vs\.?)\s+(?:the\s+)?(?:same\s+\w+\s+)?(?:last|prior|previous)\s+year",
                    re.I)
NEG_BEFORE = re.compile(r"\b(?:no|not|cannot|can't|without|unavailable|unable|never|isn't|aren't|neither|lack\w*|"
                        r"absence of)\b[^.;:]{0,40}$", re.I)
NEG_AFTER = re.compile(r"^[^.;:]{0,45}\b(?:not|cannot|can't|isn't|aren't|unavailable|n/a|impossible|"
                       r"not (?:possible|calculable|available))\b", re.I)


def check_yoy(report: dict, kpi_report: kpis.KpiReport | None) -> list[Issue]:
    if kpi_report is None or kpi_report.has_yoy():
        return []
    issues = []
    for section, text in report_sections(report):
        for sent in sentences(text):
            for m in YOY_RE.finditer(sent):
                if NEG_BEFORE.search(sent[max(0, m.start() - 60):m.start()]) or NEG_AFTER.search(sent[m.end():m.end() + 70]):
                    continue                                       # "no year-over-year comparison is possible"
                issues.append(Issue("unsupported_yoy", ERROR,
                                    "Describes a change as year-over-year (or annual / compared with last year), but the "
                                    "data has no prior-year period, so no year-over-year figure exists. The change shown "
                                    "is first-to-last or period-over-period.", _short(sent), section))
                break
    return issues


# ---------------------------------------------------------------------------------------------------------------
# 2. budget variance direction
# ---------------------------------------------------------------------------------------------------------------

OVER_RE = re.compile(r"(?:over|above|exceed\w*)\s+(?:the\s+|its\s+|their\s+|our\s+)?(?:\w+\s+)?budget|overrun|over-?spen", re.I)
UNDER_RE = re.compile(r"(?:under|below)\s+(?:the\s+|its\s+|their\s+|our\s+)?(?:\w+\s+)?budget|shortfall|short of (?:the )?budget|"
                      r"missed (?:the )?(?:\w+\s+)?budget|underrun|under-?spen", re.I)
NUM_RE = re.compile(r"(?<![\w.])([-−+])?\s?(\$)?\s?(\d[\d,]*(?:\.\d+)?)(\s?%)?")
FULL_YEAR_RE = re.compile(r"full[- ]year|for the year|overall|all 12|across the year|whole year|year to date|total", re.I)


@dataclass
class _Candidate:
    kind: str            # "revenue" or "expense"
    unit: str            # "pct" or "usd"
    value: float
    entity: str
    scope: str           # "total" or "period"


def _forms(value: float, unit: str) -> set[str]:
    a = abs(value)
    if unit == "pct":
        return {f"{a:.2f}".rstrip("0").rstrip("."), f"{a:.1f}".rstrip("0").rstrip("."), f"{a:.0f}"}
    return {f"{a:,.0f}", f"{a:.0f}"}


def variance_candidates(kpi_report: kpis.KpiReport) -> list[_Candidate]:
    out = []
    for e in kpi_report.entities:
        for key, kind, unit in (("revenue_variance_percent", "revenue", "pct"), ("revenue_variance", "revenue", "usd"),
                                ("expense_variance_percent", "expense", "pct"), ("expense_variance", "expense", "usd")):
            cell = e.totals.get(key)
            if cell is not None and cell.ok:
                out.append(_Candidate(kind, unit, cell.value, e.name, "total"))
            for _p, cells in e.periods:
                c = cells.get(key)
                if c is not None and c.ok:
                    out.append(_Candidate(kind, unit, c.value, e.name, "period"))
    return out


def expected_direction(c: _Candidate) -> str:
    """'over' or 'under' budget, from the sign (variance = actual - budget) for both revenue and expenses."""
    return "under" if c.value < 0 else "over"


def _kind_near(sent: str, pos: int) -> str | None:
    before = sent[max(0, pos - 120):pos].lower()
    cands = [(before.rfind("expens"), "expense"), (before.rfind("revenue"), "revenue"), (before.rfind("sales"), "revenue")]
    best = max(cands)
    if best[0] >= 0:
        return best[1]
    after = sent[pos:pos + 50].lower()
    for word, kind in (("expens", "expense"), ("revenue", "revenue")):
        if word in after:
            return kind
    return None


def _claimed_direction(window: str, number_pos: int) -> str | None:
    over = [m for m in OVER_RE.finditer(window)]
    under = [m for m in UNDER_RE.finditer(window)]
    if not over and not under:
        return None
    nearest = min([("over", abs(m.start() - number_pos)) for m in over] +
                  [("under", abs(m.start() - number_pos)) for m in under], key=lambda t: t[1])
    return nearest[0]


def check_budget_direction(report: dict, kpi_report: kpis.KpiReport | None) -> list[Issue]:
    if kpi_report is None:
        return []
    cands = variance_candidates(kpi_report)
    if not cands:
        return []
    entity_names = [e.name for e in kpi_report.entities if e.name != kpis.CONSOLIDATED]
    issues, seen = [], set()
    for section, text in report_sections(report):
        for sent in sentences(text):
            mentioned = [n for n in entity_names if n.lower() in sent.lower()]
            for m in NUM_RE.finditer(sent):
                digits, dollar, pct = m.group(3), bool(m.group(2)), bool(m.group(4))
                if not (dollar or pct):
                    continue
                unit = "pct" if pct else "usd"
                kind = _kind_near(sent, m.start())
                if kind is None:
                    continue
                lo, hi = max(0, m.start() - 45), min(len(sent), m.end() + 45)
                claimed = _claimed_direction(sent[lo:hi], m.start() - lo)
                if claimed is None:
                    continue
                full_year = bool(FULL_YEAR_RE.search(sent[max(0, m.start() - 70):m.start()]))
                pool = [c for c in cands if c.kind == kind and c.unit == unit and digits in _forms(c.value, unit)
                        and (not mentioned or c.entity in mentioned or c.entity == kpis.CONSOLIDATED and not mentioned)
                        and (c.scope == "total" or not full_year)]
                if full_year and any(c.scope == "total" for c in pool):
                    pool = [c for c in pool if c.scope == "total"]
                if not pool or any(expected_direction(c) == claimed for c in pool):
                    continue
                key = (section, sent, digits)
                if key in seen:
                    continue
                seen.add(key)
                truth = expected_direction(pool[0])
                word = lambda d: ("below" if d == "under" else "above") if kind == "revenue" else d    # noqa: E731
                issues.append(Issue(
                    "budget_direction", ERROR,
                    f"The {kind} variance {m.group(0).strip()} is described as {word(claimed)} budget, but the verified "
                    f"variance (actual minus budget) shows {kind} {word(truth)} budget"
                    f"{' (favorable)' if (kind == 'expense') == (truth == 'under') else ' (unfavorable)'}.",
                    _short(sent), section))
    return issues


# ---------------------------------------------------------------------------------------------------------------
# 3. unsupported causal claims
# ---------------------------------------------------------------------------------------------------------------

CAUSAL_RE = re.compile(
    r"\bbecause\b|\bcaus(?:e|es|ed|ing)\b|\bdue to\b|\bdriven by\b|\b(?:main|primary|key|root|biggest|largest)\s+"
    r"(?:driver|cause|reason|contributor)\b|\bdrivers? of\b|\bexplain(?:s|ed)?\b|\bas a result of\b|"
    r"\bresult(?:s|ed|ing)?\s+(?:in|from)\b|\bleading to\b|\bled to\b|\battribut(?:able|e|ed|es)\s+to\b|"
    r"\bresponsible for\b|\bthe reason\b|\breflects?\b|\bis why\b|\bstems? from\b", re.I)
HEDGE_RE = re.compile(r"\b(?:may|might|could|possible|possibly|potential|potentially|hypothes\w+|whether|test|if|unclear|"
                      r"would|appears?|suggest\w*|consistent with|investigate|determine|identify|document\w*|confirm\w*|"
                      r"establish\w*|check|review|trace|find|pull|compare|ask|verify|until|before drawing)\b", re.I)
DENIAL_RE = re.compile(r"\b(?:no|not|cannot|without|unknown|neither|nor)\b\s+(?:\w+\s+){0,3}"
                       r"(?:caus\w+|reasons?|drivers?|attribut\w+)", re.I)


# "X cannot be calculated because Y was not provided" explains missing data; it is not a business-cause claim.
MISSING_DATA_RE = re.compile(r"\b(?:not provided|not available|unavailable|missing|no\s+(?:\w+\s+){0,2}(?:data|figures?|information)|not (?:stated|given|supplied|included)|cannot be (?:calculated|determined|stated|assessed|identified|established))\b", re.I)
CAUSE_DENIED_RE = re.compile(r"\bcaus\w*\b[^.]{0,60}\b(?:not|cannot|can't|unknown|unclear|unestablished)\b|" + r"\b(?:not|cannot|can't)\b[^.]{0,40}\b(?:identified|established|determined)\b", re.I)


def check_causal(report: dict) -> list[Issue]:
    issues = []
    for section, text in report_sections(report):
        if section.startswith(("calculation", "limitation")):
            continue
        for sent in sentences(text):
            m = CAUSAL_RE.search(sent)
            if m is None or HEDGE_RE.search(sent) or DENIAL_RE.search(sent) or CAUSE_DENIED_RE.search(sent):
                continue
            if MISSING_DATA_RE.search(sent) and m.group(0).lower() in ("because", "due to"):
                continue
            issues.append(Issue("causal_claim", WARNING,
                                f"Causal wording (“{m.group(0)}”) without support: the data shows trends, not causes. "
                                "Rephrase as a description, or as a hypothesis to test.", _short(sent), section))
    return issues


# ---------------------------------------------------------------------------------------------------------------
# entry points
# ---------------------------------------------------------------------------------------------------------------

def check_report(report: dict, kpi_report: kpis.KpiReport | None = None) -> list[Issue]:
    """All issues found. With no KPI report (a free-text request) only the causal-wording check applies."""
    if not isinstance(report, dict):
        return []
    issues = check_budget_direction(report, kpi_report) + check_yoy(report, kpi_report) + check_causal(report)
    return issues[:20]


def attach_validation(report: dict, kpi_report: kpis.KpiReport | None = None) -> dict:
    """Add a `validation` block to the report (code-generated, never by the model) and return the report."""
    issues = check_report(report, kpi_report)
    report["validation"] = {"checked_by": "deterministic Python checks (report_checks.py)",
                            "kpi_data_available": kpi_report is not None,
                            "errors": sum(i.severity == ERROR for i in issues),
                            "warnings": sum(i.severity == WARNING for i in issues),
                            "issues": [asdict(i) for i in issues]}
    return report


def validation_errors(report: dict) -> list[dict]:
    """The error-level issues recorded on a report (empty if none, or if the report was never checked)."""
    v = report.get("validation") if isinstance(report, dict) else None
    if not isinstance(v, dict):
        return []
    return [i for i in v.get("issues", []) if isinstance(i, dict) and i.get("severity") == ERROR]
