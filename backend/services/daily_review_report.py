"""
Daily Work Review PDF builder (per-person, single-day) — branded via
pdf_branding.py's shared header/colors/date-time format (Phase I), plus a
matplotlib bar chart (pdf_charts.py) of the day's time breakdown and a
matplotlib gantt-style timeline strip of the effective segments (the gantt
chart is specific to this report, so it stays local).

Kept in its own module (rather than inline in routers/activity.py, where
the old raw-canvas version lived) so the matplotlib import — a dependency
added specifically for charted reports — stays isolated to a couple of
files instead of spreading into the routers.

Callers (backend/routers/activity.py::daily_report) are responsible for
converting UTC-valued timestamps to local time before calling in — every
datetime this module takes or returns is treated as already local.
"""
import datetime
import io

import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

from .pdf_branding import dmy, hhmm_12h, tbl_style, build_branded_header, PDF_DARK, PDF_LIGHT, PDF_MID
from .pdf_charts import render_bar_chart_png

# Fixed verdict -> color mapping, used identically by the bar chart and the
# gantt strip so one color always means the same state on the page.
VERDICT_COLORS = {
    'working': '#22C55E',
    'not_working': '#F59E0B',
    'smoking': '#EF4444',
    'phone': '#8B5CF6',
    'missing': '#9CA3AF',
}
VERDICT_LABELS = {
    'working': 'Working',
    'not_working': 'Not Working',
    'smoking': 'Smoking',
    'phone': 'Phone',
    'missing': 'Missing',
}
_BAR_ORDER = ['working', 'not_working', 'smoking', 'phone', 'missing']

# Phrases a factual, no-employment-action summary must never contain (see
# build_daily_review_summary's docstring) — checked by this module's own
# tests, not at runtime, so a false positive here never breaks report
# generation for a real user.
_NO_VERDICT_LANGUAGE = ('fire', 'terminat', 'hire', 'disciplin', 'warning letter', 'dismiss')


def _fmt_hms(seconds) -> str:
    """'1h 05m' / '5m 30s' / '12s' — mirrors export_service.py's own
    _fmt_hms(), duplicated per this codebase's established
    "each module owns its own small formatters" convention."""
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f'{h}h {m:02d}m'
    if m:
        return f'{m}m {s:02d}s'
    return f'{s}s'


def render_state_bar_chart_png(totals: dict) -> bytes:
    """Bar chart of the day's 5 verdict buckets, in minutes. `totals` is
    exactly the dict activity.py's _totals() already computes — no new
    aggregation here. Thin wrapper over the shared, generalized chart
    renderer (pdf_charts.py), fixed to this report's own verdict order/
    colors/labels."""
    labels = [VERDICT_LABELS[v] for v in _BAR_ORDER]
    seconds = [totals.get(f'{v}_seconds', 0) or 0 for v in _BAR_ORDER]
    bar_colors = [VERDICT_COLORS[v] for v in _BAR_ORDER]
    return render_bar_chart_png(labels, seconds, bar_colors)


def render_gantt_timeline_png(effective_segments: list, day_start: datetime.datetime,
                               day_end: datetime.datetime) -> bytes:
    """Single-row broken_barh strip spanning day_start -> day_end: the day
    divided into colored segments, one per entry in `effective_segments`
    (start/end must already be local, naive datetimes) — drawn straight
    from the already-computed effective timeline (missing-time segments
    included via activity.py's _add_missing_gaps), nothing recomputed."""
    if day_end <= day_start:
        day_end = day_start + datetime.timedelta(minutes=1)

    fig, ax = plt.subplots(figsize=(6.5, 1.7), dpi=150)

    seen = []
    for s in effective_segments:
        start, end = s.get('start'), s.get('end')
        if not start or not end or end <= start:
            continue
        v = s.get('verdict', 'not_working')
        color = VERDICT_COLORS.get(v, VERDICT_COLORS['not_working'])
        ax.broken_barh([(mdates.date2num(start), mdates.date2num(end) - mdates.date2num(start))],
                        (0, 1), facecolors=color, edgecolors='none')
        if v not in seen:
            seen.append(v)

    ax.set_xlim(mdates.date2num(day_start), mdates.date2num(day_end))
    ax.set_ylim(0, 1)
    ax.set_yticks([])
    ax.xaxis_date()
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%I:%M %p'))
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=4))
    plt.setp(ax.get_xticklabels(), fontsize=7.5)
    for spine in ('top', 'right', 'left'):
        ax.spines[spine].set_visible(False)

    handles = [plt.Rectangle((0, 0), 1, 1, color=VERDICT_COLORS[v]) for v in _BAR_ORDER if v in seen]
    if handles:
        ax.legend(handles, [VERDICT_LABELS[v] for v in _BAR_ORDER if v in seen],
                   loc='upper center', bbox_to_anchor=(0.5, -0.55),
                   ncol=len(handles), frameon=False, fontsize=8)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', facecolor='white')
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def _episode_count(effective_segments: list, verdict: str) -> int:
    """Contiguous runs of one verdict count as a single 'episode' — a
    20-minute smoking break split across 3 raw segments is one episode,
    not three."""
    count = 0
    prev = None
    for s in sorted(effective_segments, key=lambda s: s['start']):
        v = s.get('verdict')
        if v == verdict and prev != verdict:
            count += 1
        prev = v
    return count


def _notable_pattern_sentence(effective_segments: list) -> str:
    """Splits the working/not-working segments at their midpoint and, only
    when working% swings by >=25 percentage points between the two
    halves, names the shift (e.g. "dropped after 5 PM"). Silent — returns
    "" — when there's no real swing; never forces a sentence."""
    working_like = [s for s in effective_segments if s.get('verdict') in ('working', 'not_working')]
    if len(working_like) < 2:
        return ""
    day_lo = min(s['start'] for s in working_like)
    day_hi = max(s['end'] for s in working_like)
    mid = day_lo + (day_hi - day_lo) / 2

    def _pct(segs):
        w = sum((s['end'] - s['start']).total_seconds() for s in segs if s['verdict'] == 'working')
        nw = sum((s['end'] - s['start']).total_seconds() for s in segs if s['verdict'] == 'not_working')
        denom = w + nw
        return (w / denom * 100) if denom > 0 else None

    p1 = _pct([s for s in working_like if s['start'] < mid])
    p2 = _pct([s for s in working_like if s['start'] >= mid])
    if p1 is None or p2 is None:
        return ""
    diff = p2 - p1
    if abs(diff) < 25:
        return ""
    when = mid.strftime('%I:%M %p').lstrip('0')
    direction = "dropped" if diff < 0 else "increased"
    return f"Working activity {direction} noticeably after around {when} compared to earlier in the day."


def build_daily_review_summary(totals: dict, effective_segments: list) -> str:
    """Natural-language summary built only from real numbers: overall
    working time, flag counts, missing time, an optional notable-pattern
    sentence, and a factual status line. Deliberately gives a manager the
    facts to decide, never a hire/fire recommendation — see
    _NO_VERDICT_LANGUAGE, which this module's tests check the output
    against."""
    working = totals.get('working_seconds', 0) or 0
    notw = totals.get('not_working_seconds', 0) or 0
    tracked = working + notw
    pct = totals.get('working_pct', 0.0) or 0.0

    sentences = []
    if tracked > 0:
        sentences.append(f"Worked {_fmt_hms(working)} of {_fmt_hms(tracked)} tracked ({pct}%).")
    else:
        sentences.append("No tracked working time was recorded for this day.")

    flags = []
    smoking_n = _episode_count(effective_segments, 'smoking')
    phone_n = _episode_count(effective_segments, 'phone')
    if smoking_n:
        flags.append(f"{smoking_n} smoking episode{'s' if smoking_n != 1 else ''} "
                     f"({_fmt_hms(totals.get('smoking_seconds', 0))})")
    if phone_n:
        flags.append(f"{phone_n} phone episode{'s' if phone_n != 1 else ''} "
                     f"({_fmt_hms(totals.get('phone_seconds', 0))})")
    sentences.append(('Flags: ' + '; '.join(flags) + '.') if flags else "No flags.")

    missing = totals.get('missing_seconds', 0) or 0
    if missing >= 120:
        sentences.append(f"Missing from camera view for {_fmt_hms(missing)}.")

    pattern = _notable_pattern_sentence(effective_segments)
    if pattern:
        sentences.append(pattern)

    if pct >= 80:
        status = "Consistently met working-time expectations" + (" with minor flags noted above." if flags else ".")
    elif pct >= 50:
        status = ("Working time was moderate, with some inconsistency in presence/activity"
                  + (" and flags noted above." if flags else "."))
    else:
        status = ("Working time and presence were below expected levels"
                  + (", with flags noted above." if flags else "."))
    sentences.append(status)

    return ' '.join(sentences)


def build_daily_review_pdf(person_info: dict, date: str, totals: dict, effective_segments: list,
                            day_start: datetime.datetime, day_end: datetime.datetime) -> bytes:
    """Branded per-person Daily Work Review PDF. All datetimes
    (effective_segments' start/end, day_start, day_end) must already be
    local (the caller — activity.py's daily_report() — owns that
    conversion, same as it always has)."""
    from reportlab.lib import colors as rl_colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image

    styles = getSampleStyleSheet()
    out = io.BytesIO()
    L_MARGIN = R_MARGIN = 15 * mm
    avail_w = A4[0] - L_MARGIN - R_MARGIN
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=L_MARGIN, rightMargin=R_MARGIN,
                            topMargin=15 * mm, bottomMargin=15 * mm)
    dark, light, mid = (rl_colors.HexColor(c) for c in (PDF_DARK, PDF_LIGHT, PDF_MID))

    story = []

    # ── Logo header ───────────────────────────────────────────────────
    subtitle_html = (
        f'<b>CyberJoar PEHCHAAN</b><br/>'
        f'<font size="13">Daily Work Review</font><br/>'
        f'<font size="10.5">{person_info.get("name", "")}'
        f'{"  ·  " + person_info["pehchaan_id"] if person_info.get("pehchaan_id") else ""}</font><br/>'
        f'<font size="9" color="#6B7280">{dmy(date)}</font>'
    )
    story.append(build_branded_header(subtitle_html, avail_w))
    story.append(Spacer(1, 4 * mm))

    # ── Natural-language summary ──────────────────────────────────────
    summary = build_daily_review_summary(totals, effective_segments)
    story.append(Paragraph(f'<font size="9.5">{summary}</font>', styles['Normal']))
    story.append(Spacer(1, 4 * mm))

    # ── KPI row ────────────────────────────────────────────────────────
    kpi_w = avail_w / 4
    kpi_data = [
        ['Working', 'Not Working', 'Working %', 'Manually Reviewed'],
        [_fmt_hms(totals.get('working_seconds')), _fmt_hms(totals.get('not_working_seconds')),
         f'{totals.get("working_pct", 0)}%', _fmt_hms(totals.get('manual_override_seconds'))],
    ]
    kpi_tbl = Table(kpi_data, colWidths=[kpi_w] * 4)
    kpi_tbl.setStyle(tbl_style())
    story.append(kpi_tbl)
    story.append(Spacer(1, 5 * mm))

    # ── Time breakdown bar chart ───────────────────────────────────────
    story.append(Paragraph('<b>Time Breakdown</b>', styles['Normal']))
    story.append(Spacer(1, 2 * mm))
    bar_png = render_state_bar_chart_png(totals)
    story.append(Image(io.BytesIO(bar_png), width=avail_w, height=avail_w * (2.6 / 6.3)))
    story.append(Spacer(1, 5 * mm))

    # ── Day timeline (gantt-style strip) ────────────────────────────────
    story.append(Paragraph('<b>Day Timeline</b>', styles['Normal']))
    story.append(Spacer(1, 2 * mm))
    gantt_png = render_gantt_timeline_png(effective_segments, day_start, day_end)
    story.append(Image(io.BytesIO(gantt_png), width=avail_w, height=avail_w * (1.7 / 6.5)))
    story.append(Spacer(1, 5 * mm))

    # ── Detailed segment list — the pre-existing text detail, preserved ──
    story.append(Paragraph('<b>Effective Timeline (Detail)</b>', styles['Normal']))
    story.append(Spacer(1, 2 * mm))
    rows = [['Start', 'End', 'State', 'Note']]
    for s in sorted(effective_segments, key=lambda s: s['start']):
        tag = ' (MANUAL)' if s.get('source') == 'manual' else ''
        state_label = VERDICT_LABELS.get(s.get('verdict'), (s.get('verdict') or '').replace('_', ' ').title())
        rows.append([hhmm_12h(s['start'], seconds=True), hhmm_12h(s['end'], seconds=True),
                     state_label + tag, s.get('note', '') or ''])
    seg_w = [avail_w * 0.18, avail_w * 0.18, avail_w * 0.24, avail_w * 0.40]
    seg_tbl = Table(rows, colWidths=seg_w, repeatRows=1)
    seg_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), dark),
        ('TEXTCOLOR',  (0, 0), (-1, 0), rl_colors.white),
        ('FONTNAME',   (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME',   (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE',   (0, 0), (-1, -1), 8.5),
        ('GRID',       (0, 0), (-1, -1), 0.25, mid),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [rl_colors.white, light]),
        ('VALIGN',     (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN',      (0, 0), (1, -1), 'CENTER'),
        ('ALIGN',      (2, 0), (-1, -1), 'LEFT'),
        ('LEFTPADDING',  (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING',   (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING',(0, 0), (-1, -1), 2.5),
    ]))
    story.append(seg_tbl)

    doc.build(story)
    return out.getvalue()
