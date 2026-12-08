"""Visual identity: navy, steel blue, white cards on a light slate background, in a restrained Power BI-like layout.

Colors, the sidebar and the Deploy-button removal come from supported Streamlit settings in .streamlit/config.toml.
The CSS below only styles the custom HTML blocks (cards, banners, headings), not Streamlit's internal classes.
Green, amber and red appear only as status indicators (favorable / watch / unfavorable).
"""

from __future__ import annotations

import html

import streamlit as st

NAVY, SLATE, BLUE = "#0B1F3A", "#475569", "#4F7CAC"
PALE_BLUE, MIST, BORDER, INK, BG = "#A9C1DB", "#F3F6FA", "#D5DCE6", "#1E293B", "#F1F5F9"
GOOD, WATCH, BAD = "#2E7D5B", "#B7791F", "#B4533C"         # status colors only
TONE_COLORS = {"good": GOOD, "watch": WATCH, "bad": BAD, "neutral": BORDER}
COLORWAY = [NAVY, BLUE, "#7A8CA5", PALE_BLUE, "#2F4A6D", "#8FA9C6", SLATE, "#334155"]

CSS = f"""
<style>
.block-container {{ padding-top: 4.2rem; max-width: 1280px; }}
[data-testid="stSidebar"] .bq-brand {{ font-size: 1.75rem; font-weight: 750; letter-spacing: .2px; color: #fff;
                                       line-height: 1.1; margin: .2rem 0 0 0; }}
[data-testid="stSidebar"] .bq-brand span {{ color: {PALE_BLUE}; }}
[data-testid="stSidebar"] .bq-mark {{ display: inline-block; width: 30px; height: 30px; border-radius: 7px;
        background: linear-gradient(135deg, {BLUE}, {PALE_BLUE}); margin-right: 8px; vertical-align: -6px; }}
[data-testid="stSidebar"] .bq-tag {{ font-size: .76rem; color: {PALE_BLUE}; margin: .3rem 0 .6rem 0; line-height: 1.35; }}
.bq-title {{ color: {NAVY} !important; font-size: 2.1rem !important; font-weight: 700; margin: 0 0 .2rem 0; line-height: 1.25; }}
.bq-sub {{ color: {SLATE}; font-size: 1.02rem; margin: 0 0 1rem 0; }}
.bq-context {{ display: flex; flex-wrap: wrap; gap: .5rem 1.6rem; background: #fff; border: 1px solid {BORDER};
              border-radius: 6px; padding: .65rem 1rem; margin: 0 0 1.1rem 0; }}
.bq-context div {{ font-size: .86rem; color: {SLATE}; }}
.bq-context b {{ display: block; font-size: .68rem; text-transform: uppercase; letter-spacing: .6px; color: #64748B; }}
.bq-context span {{ color: {NAVY}; font-weight: 600; }}
.bq-kpi {{ background: #fff; border: 1px solid {BORDER}; border-top: 3px solid {BLUE}; border-radius: 6px;
          padding: .8rem 1rem; margin-bottom: .8rem; min-height: 112px; }}
.bq-kpi.good {{ border-top-color: {GOOD}; }} .bq-kpi.watch {{ border-top-color: {WATCH}; }}
.bq-kpi.bad {{ border-top-color: {BAD}; }}
.bq-kpi.na {{ border-top-color: {BORDER}; background: {MIST}; }}
.bq-kpi-label {{ color: {SLATE}; font-size: .72rem; text-transform: uppercase; letter-spacing: .5px; font-weight: 650; }}
.bq-kpi-value {{ color: {NAVY}; font-size: 1.7rem; font-weight: 700; line-height: 1.25; }}
.bq-kpi.na .bq-kpi-value {{ color: #94A3B8; }}
.bq-kpi-sub {{ color: {SLATE}; font-size: .78rem; }}
.bq-kpi-sub.good {{ color: {GOOD}; font-weight: 600; }} .bq-kpi-sub.bad {{ color: {BAD}; font-weight: 600; }}
.bq-kpi-sub.watch {{ color: {WATCH}; font-weight: 600; }}
.bq-banner {{ border-left: 4px solid {BLUE}; background: #fff; border-top: 1px solid {BORDER};
             border-right: 1px solid {BORDER}; border-bottom: 1px solid {BORDER}; padding: .65rem 1rem;
             border-radius: 4px; color: {INK}; margin: .4rem 0 .9rem 0; font-size: .92rem; }}
.bq-banner.alert {{ border-left-color: {BAD}; }} .bq-banner.warn {{ border-left-color: {WATCH}; }}
.bq-banner.ok {{ border-left-color: {GOOD}; }}
.bq-summary {{ background: #fff; border: 1px solid {BORDER}; border-left: 4px solid {NAVY}; padding: .9rem 1.1rem;
              border-radius: 4px; font-size: 1.02rem; color: {INK}; line-height: 1.55; }}
.bq-section {{ color: {NAVY}; font-weight: 700; font-size: 1.1rem; border-bottom: 2px solid {BLUE};
              padding-bottom: 4px; margin: 1.5rem 0 .75rem 0; }}
.bq-group {{ color: {SLATE}; font-weight: 650; font-size: .8rem; text-transform: uppercase; letter-spacing: .6px;
            margin: 1rem 0 .4rem 0; }}
.bq-note {{ color: {SLATE}; font-size: .85rem; margin: .2rem 0 .8rem 0; }}
.bq-highlight {{ background: #fff; border: 1px solid {BORDER}; border-left: 4px solid {BLUE}; border-radius: 4px;
                padding: .55rem .9rem; margin-bottom: .45rem; font-size: .92rem; color: {INK}; }}
.bq-highlight.good {{ border-left-color: {GOOD}; }} .bq-highlight.watch {{ border-left-color: {WATCH}; }}
.bq-highlight.bad {{ border-left-color: {BAD}; }}
.bq-stage {{ display: flex; gap: .5rem; margin: .4rem 0 .8rem 0; flex-wrap: wrap; }}
.bq-stage div {{ flex: 1 1 150px; border: 1px solid {BORDER}; background: #fff; border-radius: 6px;
                padding: .5rem .7rem; font-size: .82rem; color: {SLATE}; }}
.bq-stage b {{ display: block; color: {NAVY}; font-size: .86rem; }}
.bq-stage .done {{ border-color: {GOOD}; }} .bq-stage .active {{ border-color: {BLUE}; background: {MIST}; }}
.bq-card {{ background: #fff; border: 1px solid {BORDER}; border-radius: 8px; padding: .9rem 1.1rem; }}
.bq-card.current {{ border: 2px solid {BLUE}; }}
.bq-card h4 {{ margin: 0 0 .2rem 0; color: {NAVY}; font-size: 1.02rem; }}
.bq-pill {{ display: inline-block; background: {BLUE}; color: #fff; border-radius: 10px; padding: 1px 9px;
           font-size: .7rem; font-weight: 650; margin-left: .4rem; vertical-align: 2px; }}
</style>
"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(f"<div class='bq-title'>{html.escape(title)}</div><div class='bq-sub'>{html.escape(subtitle)}</div>",
                unsafe_allow_html=True)


def context_bar(items: list[tuple[str, str]]) -> None:
    """A strip of label/value pairs (company, reporting period, entities, ...)."""
    e = html.escape
    st.markdown("<div class='bq-context'>" + "".join(f"<div><b>{e(k)}</b><span>{e(v)}</span></div>"
                                                     for k, v in items) + "</div>", unsafe_allow_html=True)


def section(title: str) -> None:
    st.markdown(f"<div class='bq-section'>{html.escape(title)}</div>", unsafe_allow_html=True)


def group(title: str, note: str = "") -> None:
    st.markdown(f"<div class='bq-group'>{html.escape(title)}</div>"
                + (f"<div class='bq-note'>{html.escape(note)}</div>" if note else ""), unsafe_allow_html=True)


def note(text: str) -> None:
    st.markdown(f"<div class='bq-note'>{html.escape(text)}</div>", unsafe_allow_html=True)


def banner(text: str, alert: bool = False, tone: str | None = None) -> None:
    cls = "bq-banner " + (tone or ("alert" if alert else ""))
    st.markdown(f"<div class='{cls.strip()}'>{html.escape(text)}</div>", unsafe_allow_html=True)


def highlight(text: str, tone: str = "neutral") -> None:
    st.markdown(f"<div class='bq-highlight {html.escape(tone)}'>{html.escape(text)}</div>", unsafe_allow_html=True)


def kpi_card_html(label: str, value: str, sub: str = "", tip: str = "", ok: bool = True, tone: str = "neutral",
                  sub_tone: str = "neutral") -> str:
    e = html.escape
    cls = ("bq-kpi " + (tone if tone in ("good", "watch", "bad") else "")).strip() if ok else "bq-kpi na"
    return (f"<div class='{cls}' title='{e(tip, quote=True)}'>"
            f"<div class='bq-kpi-label'>{e(label)}</div><div class='bq-kpi-value'>{e(value)}</div>"
            f"<div class='bq-kpi-sub {e(sub_tone)}'>{e(sub)}</div></div>")


def cards_row(cards, per_row: int = 4) -> None:
    """Render summary.Card objects in an even grid (short rows are padded so cards keep the same width)."""
    for start in range(0, len(cards), per_row):
        chunk = cards[start:start + per_row]
        cols = st.columns(per_row)
        for col, c in zip(cols, chunk):
            col.markdown(kpi_card_html(c.label, c.value, c.sub, c.tip, c.ok, getattr(c, "tone", "neutral"),
                                       getattr(c, "sub_tone", "neutral")), unsafe_allow_html=True)


def stage_tracker(stages: list[str], done: int, active: int | None, details: list[str]) -> str:
    """HTML for the four-specialist progress strip. `done` stages are complete; `active` is running."""
    e = html.escape
    cells = []
    for i, (name, detail) in enumerate(zip(stages, details)):
        cls = "done" if i < done else ("active" if i == active else "")
        mark = "Done" if i < done else ("Running" if i == active else "Waiting")
        cells.append(f"<div class='{cls}'><b>{e(name)}</b>{e(detail)}<br><i>{mark}</i></div>")
    return "<div class='bq-stage'>" + "".join(cells) + "</div>"
