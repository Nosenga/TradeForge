"""Small SVG charts for the dashboard. build.py holds their styles and hover script."""

import html
import json

W, H, LEFT, RIGHT, TOP, BOTTOM = 720, 260, 64, 14, 12, 26


def _ticks(lo, hi, n=4):
    raw = (hi - lo) / n
    mag = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 1
    while raw < mag:
        mag /= 10
    step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)
    t = int(lo / step + (0.999999 if lo > 0 else 0)) * step
    while t <= hi:
        yield t
        t += step


def line_chart(series: dict, colors: dict, money="$") -> str:
    """{name: pd.Series by date} on one axis, with a crosshair that shows every value."""
    first = next(iter(series.values()))
    days = first.index
    lo, hi = min(v.min() for v in series.values()), max(v.max() for v in series.values())
    pad = (hi - lo) * 0.05 or 1
    lo, hi = lo - pad, hi + pad
    x = lambda i: LEFT + i * (W - LEFT - RIGHT) / max(len(days) - 1, 1)
    y = lambda v: TOP + (hi - v) / (hi - lo) * (H - TOP - BOTTOM)
    out = []
    for t in _ticks(lo, hi):
        out.append(f'<line class="grid" x1="{LEFT}" x2="{W - RIGHT}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
                   f'<text x="{LEFT - 8}" y="{y(t) + 4:.1f}" text-anchor="end">{money}{t:,.0f}</text>')
    for k in range(5):
        i = round(k * (len(days) - 1) / 4)
        anchor = "start" if k == 0 else "end" if k == 4 else "middle"
        out.append(f'<text x="{x(i):.1f}" y="{H - 6}" text-anchor="{anchor}">{days[i]:%b %Y}</text>')
    for name, v in series.items():
        pts = " ".join(f"{x(i):.1f},{y(p):.1f}" for i, p in enumerate(v))
        out.append(f'<polyline points="{pts}" stroke="{colors[name]}"/>')
    data = {"days": [f"{d:%d %b %Y}" for d in days], "left": LEFT, "right": W - RIGHT, "w": W,
            "unit": money, "series": {n: [round(float(p)) for p in v] for n, v in series.items()}}
    key = "" if len(series) < 2 else '<p class="legend">' + "".join(
        f'<span style="background:{colors[n]}"></span>{html.escape(n)}' for n in series) + "</p>"
    return (f'<div class="chart" data-chart="{html.escape(json.dumps(data, separators=(",", ":")))}">'
            f'<svg viewBox="0 0 {W} {H}">{"".join(out)}<line class="cross" y1="{TOP}" y2="{H - BOTTOM}"/></svg>'
            f'<div class="tip"></div></div>{key}')


def range_bar(value: float, low: float, high: float) -> str:
    """A result (in %) against the range it has to land in."""
    lo, hi = min(value, low) - 0.3, max(value, high) + 0.3
    x = lambda v: 20 + (v - lo) / (hi - lo) * 680
    ends = "".join(f'<text x="{x(v):.0f}" y="62" text-anchor="middle">{v:+.1f}%</text>' for v in (low, high))
    return (f'<svg class="range" viewBox="0 0 720 68"><title>Result {value:+.2f}%, pass range {low:+.1f}% to {high:+.1f}%</title>'
            f'<rect class="track" x="20" y="30" width="680" height="12" rx="4"/>'
            f'<rect class="pass" x="{x(low):.0f}" y="30" width="{x(high) - x(low):.0f}" height="12" rx="4"/>'
            f'<circle cx="{x(value):.0f}" cy="36" r="8"/>'
            f'<text class="value" x="{x(value):.0f}" y="18" text-anchor="middle">{value:+.2f}%</text>{ends}</svg>')
