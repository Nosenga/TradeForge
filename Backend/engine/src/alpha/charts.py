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


def line_chart(series: dict, colors: dict, unit="$", shade=None, height=H, bands=(), marks=()) -> str:
    """{name: pd.Series by date} on one axis, with a crosshair that shows every value.

    unit "$" or "%". shade: (first day, label) shades the chart from that day on.
    bands: (first day, last day) pairs to shade.
    marks: (day, color, note) dots on the first line.
    """
    first = next(iter(series.values()))
    days = first.index
    show = {"$": "${:,.0f}", "%": "{:g}%", "": "{:,.0f}"}[unit].format
    lo, hi = min(v.min() for v in series.values()), max(v.max() for v in series.values())
    pad = (hi - lo) * 0.05 or 1
    lo, hi = lo - pad, hi + pad
    x = lambda i: LEFT + i * (W - LEFT - RIGHT) / max(len(days) - 1, 1)
    y = lambda v: TOP + (hi - v) / (hi - lo) * (height - TOP - BOTTOM)
    out = []
    if shade:
        x0 = x(days.searchsorted(shade[0]))
        out.append(f'<rect class="shade" x="{x0:.1f}" y="{TOP}" width="{W - RIGHT - x0:.1f}" height="{height - TOP - BOTTOM}"/>'
                   f'<text x="{x0 + 8:.1f}" y="{TOP + 16}">{html.escape(shade[1])}</text>')
    for a, b in bands:
        x0, x1 = x(days.searchsorted(a)), x(days.searchsorted(b))
        out.append(f'<rect class="band" x="{x0:.1f}" y="{TOP}" width="{max(x1 - x0, 1):.1f}" height="{height - TOP - BOTTOM}"/>')
    for t in _ticks(lo, hi):
        out.append(f'<line class="grid" x1="{LEFT}" x2="{W - RIGHT}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
                   f'<text x="{LEFT - 8}" y="{y(t) + 4:.1f}" text-anchor="end">{show(t)}</text>')
    for k in range(5):
        i = round(k * (len(days) - 1) / 4)
        anchor = "start" if k == 0 else "end" if k == 4 else "middle"
        out.append(f'<text x="{x(i):.1f}" y="{height - 6}" text-anchor="{anchor}">{days[i].strftime("%b %Y" if len(days) > 100 else "%d %b")}</text>')
    for name, v in series.items():
        pts = " ".join(f"{x(i):.1f},{y(p):.1f}" for i, p in enumerate(v))
        out.append(f'<polyline points="{pts}" stroke="{colors[name]}"/>')
    for day, color, note in marks:
        i = min(days.searchsorted(day), len(days) - 1)
        out.append(f'<circle cx="{x(i):.1f}" cy="{y(first.iloc[i]):.1f}" r="5" fill="{color}" stroke="#12121a" stroke-width="2">'
                   f'<title>{html.escape(note)}</title></circle>')
    data = {"days": [f"{d:%d %b %Y}" for d in days], "left": LEFT, "right": W - RIGHT, "w": W, "unit": unit,
            "series": {n: [round(float(p), 0 if unit == "$" else 1) for p in v] for n, v in series.items()}}
    return (f'<div class="chart" data-chart="{html.escape(json.dumps(data, separators=(",", ":")))}">'
            f'<svg viewBox="0 0 {W} {height}">{"".join(out)}<line class="cross" y1="{TOP}" y2="{height - BOTTOM}"/></svg>'
            f'<div class="tip"></div></div>' + (legend({n: colors[n] for n in series}) if len(series) > 1 else ""))


def area_chart(shares, colors: dict, shade=None) -> str:
    """Stacked areas of a DataFrame of percentages, one column per series, with the same crosshair."""
    days, tops = shares.index, shares.cumsum(axis=1)
    hi = max(tops.iloc[:, -1].max(), 100) * 1.05
    x = lambda i: LEFT + i * (W - LEFT - RIGHT) / max(len(days) - 1, 1)
    y = lambda v: TOP + (hi - v) / hi * (H - TOP - BOTTOM)
    out = []
    if shade:
        x0 = x(days.searchsorted(shade[0]))
        out.append(f'<rect class="shade" x="{x0:.1f}" y="{TOP}" width="{W - RIGHT - x0:.1f}" height="{H - TOP - BOTTOM}"/>')
    for t in _ticks(0, hi):
        out.append(f'<line class="grid" x1="{LEFT}" x2="{W - RIGHT}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
                   f'<text x="{LEFT - 8}" y="{y(t) + 4:.1f}" text-anchor="end">{t:g}%</text>')
    below = [0.0] * len(days)
    for name in shares:
        top = tops[name].tolist()
        # only the days it is held, one shape per stretch
        on, start = (shares[name] > 0).tolist() + [False], None
        for i, held in enumerate(on):
            if held and start is None:
                start = i
            elif not held and start is not None:
                run = range(start, min(i + 1, len(days)))
                edge = [f"{x(k):.1f},{y(top[min(k, i - 1)]):.1f}" for k in run]
                edge += [f"{x(k):.1f},{y(below[min(k, i - 1)]):.1f}" for k in reversed(run)]
                out.append(f'<polygon points="{" ".join(edge)}" fill="{colors[name]}"/>')
                start = None
        below = top
    if shade:
        out.append(f'<text x="{x0 + 8:.1f}" y="{TOP + 12}">{html.escape(shade[1])}</text>')
    for k in range(5):
        i = round(k * (len(days) - 1) / 4)
        anchor = "start" if k == 0 else "end" if k == 4 else "middle"
        out.append(f'<text x="{x(i):.1f}" y="{H - 6}" text-anchor="{anchor}">{days[i].strftime("%b %Y" if len(days) > 100 else "%d %b")}</text>')
    data = {"days": [f"{d:%d %b %Y}" for d in days], "left": LEFT, "right": W - RIGHT, "w": W, "unit": "%",
            "series": {n: [round(float(v), 1) for v in shares[n]] for n in shares}}
    return (f'<div class="chart" data-chart="{html.escape(json.dumps(data, separators=(",", ":")))}">'
            f'<svg viewBox="0 0 {W} {H}">{"".join(out)}<line class="cross" y1="{TOP}" y2="{H - BOTTOM}"/></svg>'
            f'<div class="tip"></div></div>' + legend({n: colors[n] for n in shares}))


def legend(colors: dict) -> str:
    return '<p class="legend">' + "".join(
        f'<span style="background:{c}"></span>{html.escape(n)}' for n, c in colors.items()) + "</p>"


def strip(held, colors: dict) -> str:
    """One band under a line chart: which ticker was held each day (a Series by date)."""
    n, out, start = max(len(held) - 1, 1), [], 0
    values = held.tolist()
    x = lambda i: LEFT + i * (W - LEFT - RIGHT) / n
    for i in range(1, len(values) + 1):
        if i == len(values) or values[i] != values[start]:
            end = min(i, len(values) - 1)
            out.append(f'<rect x="{x(start):.1f}" y="2" width="{max(x(end) - x(start), 1):.1f}" height="16" fill="{colors[values[start]]}">'
                       f'<title>{html.escape(values[start])}: {held.index[start]:%d %b %Y} to {held.index[i - 1]:%d %b %Y}</title></rect>')
            start = i
    return f'<svg viewBox="0 0 {W} 20">{"".join(out)}</svg>' + legend({t: colors[t] for t in dict.fromkeys(values)})


def bars(rows, picked=None, show="{:+.1%}".format) -> str:
    """Horizontal bars for (label, number, note) rows, left of zero when negative."""
    lo, hi = min(0, *(v for _, v, _ in rows)), max(0, *(v for _, v, _ in rows))
    span = (hi - lo) or 1
    out = ['<table class="bars"><tbody>']
    for label, v, note in rows:
        left, width = (min(v, 0) - lo) / span * 100, abs(v) / span * 100
        out.append(f'<tr title="{html.escape(label)}: {show(v)}"{" class=picked" if label == picked else ""}>'
                   f'<td>{html.escape(label)}</td><td><div><i style="left:{left:.1f}%;width:{width:.1f}%"></i>'
                   f'<b style="left:{-lo / span * 100:.1f}%"></b></div></td><td>{show(v)}</td><td>{html.escape(note)}</td></tr>')
    return "".join(out) + "</tbody></table>"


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
