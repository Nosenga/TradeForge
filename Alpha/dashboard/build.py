"""Joins dashboard/sections/*.html, in name order, into dashboard/index.html.

    python Alpha/dashboard/build.py

The page opens by double-clicking and needs no server.
"""

import html
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "Backend" / "engine" / "src"))
from alpha import settings as cfg   # noqa: E402

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#0b0b0c;color:#f8fafc;font:15px/1.5 Inter,system-ui,sans-serif}
main{max-width:1500px;margin:0 auto;padding:32px 20px;display:grid;gap:24px}
.panel{min-width:0;background:#12121a;border:1px solid #1f1f2e;border-radius:16px;padding:24px}
h1,h2{margin:0;font-weight:700}h1{font-size:28px}h2{font-size:20px}
.sub,.note,.legend{color:#94a3b8;margin:4px 0 16px}.note{margin:12px 0 0;font-size:13px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th{color:#94a3b8;font-weight:500;text-align:right;padding:8px 10px;border-bottom:1px solid #2f2f3e;vertical-align:bottom}
td{text-align:right;padding:7px 10px;border-bottom:1px solid #1f1f2e;white-space:nowrap}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){text-align:left}
td i{color:#94a3b8;font-style:normal}tbody tr:hover td{background:#1a1a24}
.group td{color:#94a3b8;font-weight:600;padding-top:18px}
.tag{display:inline-block;border-radius:6px;padding:1px 8px;margin-right:4px;border:1px solid #2f2f3e;background:#1a1a24}
.tag.keeps{border-color:#3b82f6}.tag.snaps{border-color:#8b5cf6}.tag.holds{border-color:#fbbf24}
.settings td{white-space:normal;text-align:left;vertical-align:top}.settings td:first-child{color:#94a3b8;white-space:nowrap}
.heat{width:auto;font-size:11px}.heat td{padding:0;width:38px;height:28px;text-align:center!important;border:1px solid #12121a}
.heat tbody tr:hover td{background:inherit}.heat tbody th{text-align:right!important;padding:0 8px;border:0;white-space:nowrap}
.heat thead th{border:0;padding:0 0 6px;height:78px;text-align:center!important}.heat thead span{writing-mode:vertical-rl;transform:rotate(180deg);display:inline-block}
.legend{margin:14px 0 0;font-size:13px}.legend span{display:inline-block;width:14px;height:14px;border-radius:3px;margin:0 6px 0 14px;vertical-align:-2px}
"""


def home() -> str:
    rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{html.escape(v)}</td></tr>" for k, v in cfg.lines().items())
    return (f'<section class="panel"><h1>TradeForge ALPHA system</h1><p class="sub">Built {date.today():%d %B %Y}. '
            "HFM demo, research stage: nothing on this page is trading.</p>"
            f'<div class="scroll"><table class="settings"><tbody>{rows}</tbody></table></div></section>')


def build() -> Path:
    sections = HERE / "sections"
    sections.mkdir(exist_ok=True)
    (sections / "00_home.html").write_text(home(), encoding="utf-8")
    body = "\n".join(f.read_text(encoding="utf-8") for f in sorted(sections.glob("*.html")))
    out = HERE / "index.html"
    out.write_text('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                   '<meta name="viewport" content="width=device-width,initial-scale=1">'
                   f"<title>TradeForge ALPHA</title><style>{CSS}</style></head><body><main>{body}</main></body></html>",
                   encoding="utf-8")
    return out


if __name__ == "__main__":
    print("Dashboard:", build())
