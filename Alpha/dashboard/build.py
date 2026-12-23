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
.pair{display:grid;gap:24px;grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr))}.pair .panel{min-width:0}
.small{font-size:13px;margin:16px 0 0}
.pill{font-size:13px;font-weight:600;border-radius:999px;padding:2px 10px;margin-left:6px;border:1px solid;white-space:nowrap;vertical-align:2px}
.pill.ok{color:#00e676}.pill.bad{color:#ff3d57}.settings .pill{margin:0}
.chart{position:relative}svg{display:block;width:100%;height:auto}svg text{fill:#94a3b8;font-size:12px}
.grid{stroke:#1f1f2e}polyline{fill:none;stroke-width:2;stroke-linejoin:round}.cross{stroke:#64748b;visibility:hidden}
.tip{position:absolute;top:8px;display:none;pointer-events:none;background:#1a1a24;border:1px solid #2f2f3e;border-radius:8px;padding:6px 10px;font-size:13px;white-space:nowrap}
.shade{fill:#1a1a24}.band{fill:#4a3a12}
.bars td{text-align:left!important}.bars td:nth-child(2){width:55%}.bars td:nth-child(3){text-align:right!important}.bars td:nth-child(4){color:#94a3b8;white-space:normal}
.bars div{position:relative;height:14px}.bars i{position:absolute;top:0;height:14px;background:#3987e5;border-radius:4px;opacity:.55}.bars b{position:absolute;top:-4px;height:22px;width:1px;background:#64748b}
.bars .picked td:first-child{font-weight:700}.bars .picked i{opacity:1}
.roster td,.roster th{text-align:center!important}.roster td:first-child{text-align:left!important}.roster .on{background:#1d4a7d}
.calls td{min-width:90px}.calls td:nth-child(3),.calls td:nth-child(5){min-width:260px;color:#94a3b8}.calls th{text-align:left}
.rules{margin:4px 0 16px}
.range .track{fill:#1f1f2e}.range .pass{fill:#1d5c3c}.range circle{fill:#f8fafc;stroke:#12121a;stroke-width:2}.range .value{fill:#f8fafc;font-size:15px;font-weight:600}
"""

HOVER = """
document.querySelectorAll('.chart').forEach(function(box){
  var d=JSON.parse(box.dataset.chart),svg=box.querySelector('svg'),cross=box.querySelector('.cross'),tip=box.querySelector('.tip');
  svg.addEventListener('pointermove',function(e){
    var r=svg.getBoundingClientRect(),x=(e.clientX-r.left)/r.width*d.w,n=d.days.length-1;
    var i=Math.max(0,Math.min(n,Math.round((x-d.left)/(d.right-d.left)*n))),cx=d.left+i*(d.right-d.left)/n;
    cross.setAttribute('x1',cx);cross.setAttribute('x2',cx);cross.style.visibility='visible';
    tip.textContent=d.days[i]+Object.keys(d.series).map(function(k){return '  |  '+k+' '+(d.unit=='$'?'$':'')+d.series[k][i].toLocaleString('en-US')+(d.unit=='%'?'%':'')}).join('');
    tip.style.display='block';
    var px=cx/d.w*r.width;tip.style.left=Math.max(0,Math.min(r.width-tip.offsetWidth,px+12))+'px';
  });
  svg.addEventListener('pointerleave',function(){cross.style.visibility='hidden';tip.style.display='none'});
});
"""


def settings() -> str:
    rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{html.escape(v)}</td></tr>" for k, v in cfg.lines().items())
    return ('<section class="panel"><h2>My settings</h2>'
            f'<div class="scroll"><table class="settings"><tbody>{rows}</tbody></table></div></section>')


def build() -> Path:
    sections = HERE / "sections"
    sections.mkdir(exist_ok=True)
    (sections / "99_settings.html").write_text(settings(), encoding="utf-8", newline="\n")
    body = "\n".join(f.read_text(encoding="utf-8") for f in sorted(sections.glob("*.html")))
    top = (f'<header><h1>TradeForge ALPHA system</h1><p class="sub">Built {date.today():%d %B %Y}. '
           "HFM demo, research stage: nothing on this page is trading.</p></header>")
    out = HERE / "index.html"
    out.write_text('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                   '<meta name="viewport" content="width=device-width,initial-scale=1">'
                   f"<title>TradeForge ALPHA</title><style>{CSS}</style></head><body><main>{top}{body}</main><script>{HOVER}</script></body></html>",
                   encoding="utf-8", newline="\n")
    return out


if __name__ == "__main__":
    print("Dashboard:", build())
