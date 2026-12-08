"""Executive report exporters: Markdown, HTML and PDF, built from a finished analysis. No API calls.

Every export carries the review status. A report is labelled "DRAFT — pending human approval" unless a
matching sign-off exists in runs/approvals.jsonl (see approvals.py); the sign-off is local and the reviewer's
identity is not authenticated, and each export says so. Exports contain tables, not charts.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from services import approvals
from services import formatting as fmt

TITLE = "BusinessIQ AI — Executive Report"
FOOTER = ("AI-generated draft for human review. All figures were calculated by deterministic Python tools from "
          "the supplied data; the narrative was produced by AI and must be validated by a qualified person "
          "before any business decision.")


@dataclass
class ReportData:
    report: dict                                   # the analysis report (findings, ...)
    approval: str                                  # review status label
    generated: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))
    dataset: str = ""
    company: str = ""
    period: str = ""                               # reporting period the analysis covered
    entities: str = ""
    context_note: str = ""                         # set when the original analysis context is not available
    quality_note: str = ""                         # set when the report is materially incomplete
    focus: str = ""                                # selected categories and/or the user's question
    model: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    seconds: float | None = None
    cost: float | None = None
    run_timestamp: str | None = None
    kpis: list[tuple[str, str]] = field(default_factory=list)
    data_quality: list[str] = field(default_factory=list)


NO_CONTEXT = ("Not available: this analysis was run before its data context was recorded, so its company, period, "
              "entities and KPIs are not shown and are not taken from the current dashboard.")


def build_report_data(report: dict, approvals_path: Path | None = None, **meta) -> ReportData:
    problems = approvals.completeness_problems(report)
    if problems and not meta.get("quality_note"):
        meta["quality_note"] = ("INCOMPLETE: " + "; ".join(problems) + ". It cannot be approved as a complete "
                                "business analysis.")
    return ReportData(report=report, approval=approvals.status_label(report, approvals_path), **meta)


def report_data_from_context(report: dict, ctx: dict | None, approvals_path: Path | None = None,
                             **meta) -> ReportData:
    """ReportData for a finished analysis. `ctx` is that run's own stored context (services.context), or None.
    Without it the report says the context is unavailable; current dashboard values are never substituted."""
    if ctx is None:
        return build_report_data(report, approvals_path, context_note=NO_CONTEXT, **meta)
    focus = "; ".join(x for x in ([", ".join(ctx["categories"])] if ctx["categories"] else [])
                      + ([ctx["question"]] if ctx["question"] else []))
    return build_report_data(report, approvals_path, company=ctx["company"], period=ctx["period"],
                             entities=ctx["entities"], dataset=ctx["dataset"], focus=focus,
                             kpis=[tuple(k) for k in ctx["kpis"]], data_quality=list(ctx["data_quality"]), **meta)


def _lists(rd: ReportData) -> tuple[str, list, list, list, list]:
    r = rd.report
    return (str(r.get("executive_summary") or ""), list(r.get("findings") or []), list(r.get("calculations") or []),
            list(r.get("recommendations") or []), list(r.get("limitations") or []))


def _calc_parts(c) -> tuple[str, str, str]:
    if isinstance(c, dict):
        return str(c.get("metric", "")), str(c.get("inputs", "")), str(c.get("result", ""))
    return str(c), "", ""


def _validation_lines(rd: ReportData) -> list[str]:
    """Plain-text lines describing the automated consistency check recorded on the report (empty if none)."""
    v = rd.report.get("validation")
    if not isinstance(v, dict):
        return []
    issues = v.get("issues", [])
    head = (f"Automated consistency check (deterministic Python, not AI): {v.get('errors', 0)} error(s), "
            f"{v.get('warnings', 0)} wording advisory note(s).")
    return [head] + [f"[{i.get('severity', '').upper()}] {i.get('section', '')}: {i.get('message', '')} "
                     f"Text: “{i.get('excerpt', '')}”" for i in issues]


def _run_lines(rd: ReportData) -> list[tuple[str, str]]:
    rows = []
    if rd.model:
        rows.append(("Model", rd.model))
    if rd.input_tokens is not None and rd.output_tokens is not None:
        rows.append(("Tokens (input / output)", f"{rd.input_tokens:,} / {rd.output_tokens:,}"))
    if rd.seconds is not None:
        rows.append(("Response time", f"{rd.seconds:.1f} s"))
    if rd.cost is not None:
        rows.append(("Estimated cost", f"${rd.cost:.4f}"))
    if rd.run_timestamp:
        rows.append(("Run record", rd.run_timestamp))
    return rows


def _meta_lines(rd: ReportData) -> list[tuple[str, str]]:
    rows = [("Generated", rd.generated), ("Review status", rd.approval)]
    if rd.company:
        rows.append(("Company", rd.company))
    if rd.period:
        rows.append(("Reporting period", rd.period))
    if rd.entities:
        rows.append(("Entities", rd.entities))
    if rd.context_note:
        rows.append(("Analysis context", rd.context_note))
    if rd.quality_note:
        rows.append(("Report check", rd.quality_note))
    if rd.dataset:
        rows.append(("Data", rd.dataset))
    if rd.focus:
        rows.append(("Analysis focus", rd.focus))
    return rows


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _md(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def to_markdown(rd: ReportData) -> str:
    summary, findings, calcs, recs, limits = _lists(rd)
    out = [f"# {TITLE}", "", f"> **{rd.approval}**", ""]
    out += [f"- **{k}:** {v}" for k, v in _meta_lines(rd)]
    if summary:
        out += ["", "## Executive Summary", "", summary]
    if rd.kpis:
        out += ["", "## Key Performance Indicators", "", "| KPI | Value |", "|---|---|"]
        out += [f"| {_md(k)} | {_md(v)} |" for k, v in rd.kpis]
    out += ["", "## Findings", ""] + [f"{i}. {f}" for i, f in enumerate(findings, 1)] if findings else []
    if calcs:
        out += ["", "## Calculations", "", "| Metric | Inputs | Result |", "|---|---|---|"]
        out += ["| " + " | ".join(_md(p) for p in _calc_parts(c)) + " |" for c in calcs]
    if recs:
        out += ["", "## Recommendations", ""] + [f"{i}. {r}" for i, r in enumerate(recs, 1)]
    if limits:
        out += ["", "## Limitations", ""] + [f"- {l}" for l in limits]
    if rd.data_quality:
        out += ["", "## Data Quality Notes", ""] + [f"- {d}" for d in rd.data_quality]
    if _validation_lines(rd):
        out += ["", "## Automated Consistency Check", ""] + [f"- {x}" for x in _validation_lines(rd)]
    run = _run_lines(rd)
    if run:
        out += ["", "## Run Details", ""] + [f"- **{k}:** {v}" for k, v in run]
    out += ["", "## Review and Approval", "", f"Status: **{rd.approval}**", "", approvals.DISCLOSURE, "", "---", "",
            f"*{FOOTER}*", ""]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# HTML (single self-contained file)
# ---------------------------------------------------------------------------

_CSS = """
body{font-family:'Segoe UI',Helvetica,Arial,sans-serif;color:#1E293B;max-width:900px;margin:32px auto;padding:0 24px;line-height:1.5}
header{background:#0B1F3A;color:#fff;padding:22px 28px;border-radius:6px}
header .brand{font-size:12px;letter-spacing:1.5px;text-transform:uppercase;color:#A9C1DB;margin-bottom:4px}
header h1{margin:0;font-size:24px;font-weight:650}
header .tag{color:#A9C1DB;font-size:13px;margin-top:2px}
.status.approved{background:#DDEFE6;color:#1F5C41}.status.rejected{background:#F3DED8;color:#8A3B28}
li{margin-bottom:6px}h2{break-after:avoid}table,li{break-inside:avoid}
.status{display:inline-block;margin-top:10px;padding:4px 12px;border-radius:4px;background:#E8EEF5;color:#0B1F3A;font-weight:600;font-size:13px}
h2{color:#0B1F3A;border-bottom:2px solid #4F7CAC;padding-bottom:4px;margin-top:32px;font-size:17px}
table{border-collapse:collapse;width:100%;font-size:14px}
th{background:#0B1F3A;color:#fff;text-align:left;padding:7px 10px}
td{border-bottom:1px solid #D5DCE6;padding:7px 10px;vertical-align:top}
.meta td:first-child{width:180px;color:#475569;font-weight:600}
.summary{background:#F3F6FA;border-left:4px solid #4F7CAC;padding:12px 16px}
.note{color:#475569;font-size:12.5px;margin-top:28px;border-top:1px solid #D5DCE6;padding-top:10px}
@media print{body{margin:0}}
"""


def _table(rows: list[list[str]], head: list[str] | None = None, cls: str = "") -> str:
    e = html.escape
    th = "<tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>" if head else ""
    body = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}">{th}{body}</table>'


def to_html(rd: ReportData) -> str:
    e = html.escape
    summary, findings, calcs, recs, limits = _lists(rd)
    cls = "approved" if rd.approval.startswith("Approved") else "rejected" if rd.approval.startswith("Rejected") else ""
    parts = [f"<header><div class='brand'>BusinessIQ AI</div><h1>{e(TITLE)}</h1>"
             f"<div class='tag'>Intelligent Business Performance &amp; Operations Analyst</div>"
             f"<span class='status {cls}'>{e(rd.approval)}</span></header>",
             _table([list(r) for r in _meta_lines(rd)], cls="meta")]
    if summary:
        parts.append(f"<h2>Executive Summary</h2><div class='summary'>{e(summary)}</div>")
    if rd.kpis:
        parts.append("<h2>Key Performance Indicators</h2>" + _table([list(r) for r in rd.kpis], ["KPI", "Value"]))
    if findings:
        parts.append("<h2>Findings</h2><ol>" + "".join(f"<li>{e(str(f))}</li>" for f in findings) + "</ol>")
    if calcs:
        parts.append("<h2>Calculations</h2>" + _table([list(_calc_parts(c)) for c in calcs], ["Metric", "Inputs", "Result"]))
    if recs:
        parts.append("<h2>Recommendations</h2><ol>" + "".join(f"<li>{e(str(r))}</li>" for r in recs) + "</ol>")
    if limits:
        parts.append("<h2>Limitations</h2><ul>" + "".join(f"<li>{e(str(l))}</li>" for l in limits) + "</ul>")
    if rd.data_quality:
        parts.append("<h2>Data Quality Notes</h2><ul>" + "".join(f"<li>{e(d)}</li>" for d in rd.data_quality) + "</ul>")
    if _validation_lines(rd):
        parts.append("<h2>Automated Consistency Check</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in _validation_lines(rd)) + "</ul>")
    if _run_lines(rd):
        parts.append("<h2>Run Details</h2>" + _table([list(r) for r in _run_lines(rd)], cls="meta"))
    parts.append(f"<h2>Review and Approval</h2><p><strong>{e(rd.approval)}</strong></p><p>{e(approvals.DISCLOSURE)}</p>")
    parts.append(f"<p class='note'>{e(FOOTER)}</p>")
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{e(TITLE)}</title>"
            f"<style>{_CSS}</style></head><body>{''.join(parts)}</body></html>")


# ---------------------------------------------------------------------------
# PDF (fpdf2; built-in fonts only, so text is reduced to Latin-1)
# ---------------------------------------------------------------------------

_REPLACE = {"—": "-", "–": "-", "−": "-", "‘": "'", "’": "'", "“": '"', "”": '"',
            "•": "-", "≥": ">=", "≤": "<=", "→": "->", " ": " ", "…": "...",
            "▲": "+", "▼": "-"}


def _latin1(text: object) -> str:
    s = str(text)
    for k, v in _REPLACE.items():
        s = s.replace(k, v)
    return s.encode("latin-1", "replace").decode("latin-1")


def _soft_wrap(text: str, width: int = 60) -> str:
    """Break very long unbroken strings so the PDF layout engine can always wrap them."""
    return " ".join(w if len(w) <= width else " ".join(w[i:i + width] for i in range(0, len(w), width))
                    for w in text.split(" "))


def to_pdf(rd: ReportData) -> bytes:
    from fpdf import FPDF

    summary, findings, calcs, recs, limits = _lists(rd)
    navy, slate = (11, 31, 58), (71, 85, 105)

    class Doc(FPDF):
        def footer(self) -> None:
            self.set_y(-12)
            self.set_font("Helvetica", "", 8)
            self.set_text_color(*slate)
            self.cell(0, 6, _latin1(f"{rd.approval[:70]}   |   Page {self.page_no()}"), align="C")

    pdf = Doc(format="A4")
    pdf.set_auto_page_break(True, margin=16)
    pdf.set_margins(18, 16, 18)
    pdf.add_page()

    def para(text: object, size: int = 10, style: str = "", color=(30, 41, 59), indent: float = 0) -> None:
        pdf.set_font("Helvetica", style, size)
        pdf.set_text_color(*color)
        pdf.set_x(pdf.l_margin + indent)
        pdf.multi_cell(0, 5.2, _soft_wrap(_latin1(text)), new_x="LMARGIN", new_y="NEXT")

    def heading(text: str) -> None:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 12.5)
        pdf.set_text_color(*navy)
        pdf.cell(0, 7, _latin1(text), new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(79, 124, 172)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(2)

    def pairs(rows: list[tuple[str, str]]) -> None:
        for k, v in rows:
            para(f"{k}: {v}", 9.5)

    pdf.set_fill_color(*navy)
    pdf.rect(0, 0, pdf.w, 26, style="F")
    pdf.set_xy(18, 8)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 8, _latin1(TITLE), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_x(18)
    pdf.cell(0, 6, _latin1(rd.approval), new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(31)
    pairs(_meta_lines(rd))
    if summary:
        heading("Executive Summary")
        para(summary, 10.5)
    if rd.kpis:
        heading("Key Performance Indicators")
        for k, v in rd.kpis:
            para(f"{k}: {v}", 10)
    if findings:
        heading("Findings")
        for i, f in enumerate(findings, 1):
            para(f"{i}. {f}")
            pdf.ln(0.8)
    if calcs:
        heading("Calculations")
        for c in calcs:
            m, inputs, result = _calc_parts(c)
            para(m, 10, "B")
            if inputs:
                para(f"Inputs: {inputs}", 9, color=slate, indent=4)
            if result:
                para(f"Result: {result}", 9.5, indent=4)
            pdf.ln(0.8)
    if recs:
        heading("Recommendations")
        for i, r in enumerate(recs, 1):
            para(f"{i}. {r}")
            pdf.ln(0.8)
    if limits:
        heading("Limitations")
        for l in limits:
            para(f"- {l}")
    if rd.data_quality:
        heading("Data Quality Notes")
        for d in rd.data_quality:
            para(f"- {d}", 9.5)
    if _validation_lines(rd):
        heading("Automated Consistency Check")
        for x in _validation_lines(rd):
            para(f"- {x}", 9.5)
    if _run_lines(rd):
        heading("Run Details")
        pairs(_run_lines(rd))
    heading("Review and Approval")
    para(f"Status: {rd.approval}", 10, "B")
    para(approvals.DISCLOSURE, 9.5)
    pdf.ln(3)
    para(FOOTER, 8.5, "I", slate)
    return bytes(pdf.output())
