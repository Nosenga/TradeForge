"""
Prompt 1: how each asset moves. Training window only.

Run from Backend/engine/src:  python -m alpha.asset_study
Writes Alpha/results/asset_profiles.csv, Alpha/reports/asset_study.md and the
01_assets dashboard section.
"""

import html

import pandas as pd

from alpha import labels, prices
from alpha import settings as cfg

ORDER = ["KEEPS GOING", "SNAPS BACK", "HOLDS UP"]


def study(s=None, inst=None, path=None):
    """(profiles table, correlation table, tickers with no data)."""
    s, inst = s or cfg.load(), inst or cfg.instruments()
    start, end = s.train
    data = prices.closes(until=end, path=path)
    if s.market not in data:
        raise SystemExit(f"No prices for {s.market}. Run: python -m alpha.prices")
    market, rows, lined = data[s.market], [], {}
    missing = [t for t in s.study if t not in data]
    for t in s.study:
        if t in missing:
            continue
        meta = inst[t]
        close = data[t]
        p = labels.profile(
            close, market, start, end,
            bars=labels.EVERY_DAY_BARS if meta["type"] == "crypto" else labels.MARKET_BARS,
            swap_per_year=meta["swap_per_year"] or 0.0)
        rows.append({"ticker": t, "type": meta["type"], **p})
        lined[t] = labels.on_market_days(close, market).pct_change(fill_method=None).loc[start:]
    table = pd.DataFrame(rows).set_index("ticker")
    table["plain"] = [plain(t, r) for t, r in table.iterrows()]
    return table, pd.DataFrame(lined).corr(), missing


def plain(ticker: str, r) -> str:
    def says(value, n, least, yes, no):
        return "too few " + ("new highs" if least == 6 else "quick drops") + " to judge" if n < least \
            else yes if value > 0 else no
    c = r["correlation"]
    parts = [
        says(r["keeps_going"], r["keeps_going_events"], 6,
             "keeps going after new highs", "doesn't keep going after new highs"),
        says(r["snaps_back"], r["snaps_back_events"], 12,
             "bounces after quick drops", "doesn't bounce after quick drops"),
        "moves against the market" if c < -0.2 else "barely moves with the market" if c < 0.2
        else "moves partly with the market" if c < 0.5 else "moves with the market",
    ]
    if "HOLDS UP" in r["labels"]:
        parts.append("holds up when the market falls")
    dd = -r["max_drawdown"]
    parts.append("smooth ride" if dd < 0.15 else "bumpy ride" if dd < 0.30 else "rough ride")
    return f"{ticker}: {', '.join(parts)}."


def pct(v, sign=False):
    return "n/a" if v is None or pd.isna(v) else f"{v * 100:{'+' if sign else ''}.1f}%"


def notes(table, missing, s):
    out = []
    for t, r in table.iterrows():
        if r["line_from"] is None or pd.isna(r["line_from"]):
            continue
        if (r["line_from"] - pd.Timestamp(s.train[0])).days > 10:
            out.append(f"{t} has no 200-day line until {r['line_from'].date()} (HFM's prices start too late), "
                       "so its trend numbers cover less of the window.")
    if missing:
        out.append("Not studied yet, prices still to download: " + ", ".join(missing) + ".")
    return out


def write_report(table, missing, s):
    md = ["# How each asset moves", "",
          f"Training window only: {s.train[0]} to {s.train[1]}. Market ticker: {s.market}. "
          "These labels say which kind of strategy is worth testing on an asset. They are not trade signals.", ""]
    for lab in ORDER + ["NO LABEL"]:
        hit = table[[lab in ls if lab != "NO LABEL" else not ls for ls in table["labels"]]]
        md += [f"## {lab.capitalize()} ({len(hit)})", ""]
        md += [f"- {p}" for p in hit["plain"]] or ["- none"]
        md.append("")
    md += ["## Things to know", "",
           "- HOLDS UP is judged after HFM's overnight charge, at December 2026 rates, because a safe asset is held for weeks.",
           "- With only a handful of events per asset, a label is a hint about what to test, not proof."]
    md += [f"- {n}" for n in notes(table, missing, s)]
    (cfg.HOME / "reports" / "asset_study.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")


def heat(v):
    """Blue for moving together, red for opposite, gray for unrelated."""
    end = (57, 135, 229) if v >= 0 else (230, 103, 103)
    mid, k = (56, 56, 56), min(abs(v), 1) ** 0.8
    return "#%02x%02x%02x" % tuple(round(m + (e - m) * k) for m, e in zip(mid, end))


def write_section(table, corr, missing, s):
    e = html.escape
    out = ['<section class="panel"><h2>How each asset moves</h2>',
           f'<p class="sub">Training years only ({s.train[0]} to {s.train[1]}), {len(table)} assets. '
           'Hover a column title for what it means.</p>', '<div class="scroll"><table><thead><tr>']
    heads = [("Asset", ""), ("Labels", "What kind of strategy is worth testing on it"),
             ("Return / year", "Price change per year"), ("Max drop", "Largest fall from a peak"),
             ("Uptrend days", "Share of days that started above the 200-day line"),
             ("Trend gap", "Yearly return on uptrend days minus downtrend days"),
             ("After new high", "Next 20 days after a 50-day high, compared with a normal 20 days (number of events)"),
             ("After quick drop", "Next 5 days after RSI(2) under 10 above the line, compared with a normal 5 days (number of events)"),
             ("Same, below line", "The same drop when the price is below its 200-day line"),
             ("With market", f"Daily correlation with {s.market}"),
             ("Market falling", f"Yearly return on {s.market}'s downtrend days, after HFM's overnight charge"),
             ("Overnight / year", "What HFM charges to hold it long for a year"),
             ("Calm / wild day", "Average size of a daily move")]
    out += [f'<th title="{e(t)}">{e(h)}</th>' for h, t in heads] + ["</tr></thead><tbody>"]
    for typ, g in table.groupby("type", sort=False):
        out.append(f'<tr class="group"><td colspan="{len(heads)}">{e(typ.capitalize())}</td></tr>')
        for t, r in g.iterrows():
            tags = "".join(f'<span class="tag {l.split()[0].lower()}">{l.lower()}</span>' for l in r["labels"]) or "none"
            cells = [f"<b>{t}</b>", tags, pct(r["return_per_year"], True), pct(r["max_drawdown"]),
                     pct(r["uptrend_share"]), pct(r["trend_gap"], True),
                     f'{pct(r["keeps_going"], True)} <i>({r["keeps_going_events"]})</i>',
                     f'{pct(r["snaps_back"], True)} <i>({r["snaps_back_events"]})</i>',
                     f'{pct(r["snaps_back_below"], True)} <i>({r["snaps_back_below_events"]})</i>',
                     f'{r["correlation"]:.2f}', pct(r["market_falls_after_swap"], True),
                     pct(r["swap_per_year"], True), f'{pct(r["calm_move"])} / {pct(r["wild_move"])}']
            out.append(f'<tr title="{e(r["plain"])}">' + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    out.append("</tbody></table></div>")
    out += [f'<p class="note">{e(n)}</p>' for n in notes(table, missing, s)]
    out.append('</section><section class="panel"><h2>Which assets move together</h2>'
               '<p class="sub">1 means they move the same way every day, 0 means unrelated, '
               'below 0 means opposite.</p><div class="scroll"><table class="heat"><thead><tr><th></th>')
    out += [f"<th><span>{t}</span></th>" for t in corr] + ["</tr></thead><tbody>"]
    for a in corr.index:
        out.append(f"<tr><th>{a}</th>" + "".join(
            f'<td style="background:{heat(corr.at[a, b])}" title="{a} and {b}: {corr.at[a, b]:.2f}">'
            f"{corr.at[a, b]:.1f}</td>" for b in corr) + "</tr>")
    out.append('</tbody></table></div><p class="legend"><span style="background:#e66767"></span>opposite'
               '<span style="background:#383838"></span>unrelated'
               '<span style="background:#3987e5"></span>together</p></section>')
    (cfg.HOME / "dashboard" / "sections" / "01_assets.html").write_text("\n".join(out), encoding="utf-8", newline="\n")


def main():
    s = cfg.load()
    table, corr, missing = study(s)
    (cfg.HOME / "results").mkdir(exist_ok=True)
    csv = table.drop(columns="plain").assign(labels=[" | ".join(x) for x in table["labels"]])
    csv.to_csv(cfg.HOME / "results" / "asset_profiles.csv", float_format="%.6g", date_format="%Y-%m-%d", lineterminator="\n")
    write_report(table, missing, s)
    write_section(table, corr, missing, s)
    import runpy
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    for p in table["plain"]:
        print(p)
    for n in notes(table, missing, s):
        print("NOTE", n)
    n = {l: sum(l in x for x in table["labels"]) for l in ORDER}
    print(f"\nFINGERPRINT P1: tickers={len(table)}/{len(s.study)}, keeps_going={n['KEEPS GOING']}, "
          f"snaps_back={n['SNAPS BACK']}, holds_up={n['HOLDS UP']}")


if __name__ == "__main__":
    main()
