"""
Shared matplotlib chart rendering for PDF reports — Phase I. Generalizes
daily_review_report.py's original render_state_bar_chart_png() (which
hardcoded the 5 daily-verdict buckets) into a reusable bar chart over
arbitrary labels/values/colors, so Person Activity Report, Attendance, and
Premises can each embed a chart of whatever breakdown they already compute,
without re-implementing matplotlib setup. The matplotlib import stays
isolated to this one module, same reasoning as Phase F.
"""
import io

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def _fmt_hms(seconds) -> str:
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f'{h}h {m:02d}m'
    if m:
        return f'{m}m {s:02d}s'
    return f'{s}s'


def render_bar_chart_png(labels: list, values: list, colors: list,
                          value_labels: list = None, ylabel: str = 'Minutes',
                          value_scale: float = 1 / 60.0, figsize=(6.3, 2.6)) -> bytes:
    """A bar chart of arbitrary label/value/color triples. `values` are raw
    numbers (seconds by default — scaled by `value_scale` for the y-axis);
    pass `value_scale=1, ylabel='Employees'` (or similar) for a plain
    count-based chart instead of a duration one. `value_labels`, if given,
    are the exact strings burned in above each bar; by default each is the
    h/m/s-formatted duration of its own value. Returns PNG bytes ready for
    a reportlab Image flowable."""
    scaled = [v * value_scale for v in values]
    if value_labels is None:
        value_labels = [_fmt_hms(v) for v in values]

    fig, ax = plt.subplots(figsize=figsize, dpi=150)
    bars = ax.bar(labels, scaled, color=colors, width=0.6)
    top = max(scaled + [1.0])
    for bar, lbl, v in zip(bars, value_labels, values):
        if v and v > 0:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + top * 0.02,
                    lbl, ha='center', va='bottom', fontsize=8, color='#1F2937')
    ax.set_ylabel(ylabel, fontsize=9)
    ax.set_ylim(0, top * 1.2)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.tick_params(axis='both', labelsize=8.5)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format='png', facecolor='white')
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()
