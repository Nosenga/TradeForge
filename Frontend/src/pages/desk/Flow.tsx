import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Activity } from 'lucide-react';
import { desk, kept } from '../../api/client';
import { every } from '../../components/life';
import { Card, clock, nice, num, problem, quote } from './shared';
import type { FlowNote, Range } from './shared';

interface Bar { t: number; o: number; h: number; l: number; c: number; volume: number; delta: number; net: number; cvd: number; absorbed: number; diverged: number }
interface FlowData {
  symbol: string; minutes: number; real: boolean; bars: Bar[]; stale: boolean; hour: number | null;
  check: { candles: number; same: number; colour: number } | null;
}

const UP = '#00e676', DOWN = '#ff3d57', GOLD = '#fbbf24', LINE = '#8b5cf6';
const VERDICT = { agrees: 'text-trade-green', against: 'text-trade-red', unclear: 'text-text-secondary' };

/** One line under a sweep: does order flow agree? Opens the chart for that market. */
export const FlowLine: React.FC<{ flow?: FlowNote | null; side: 'BUY' | 'SELL'; onOpen: () => void }> = ({ flow, side, onOpen }) => flow ? (
  <button type="button" onClick={onOpen} className="mt-2 flex items-start gap-2 text-left text-xs text-text-secondary hover:text-text-primary transition-colors" title="Show the order flow chart">
    <Activity className="w-3.5 h-3.5 mt-0.5 shrink-0" />
    <span>Order flow {flow.real ? '' : '(estimate) '}
      <b className={VERDICT[flow.verdict]}>{flow.verdict === 'agrees' ? `agrees with a ${side.toLowerCase()}` : flow.verdict === 'against' ? `is against a ${side.toLowerCase()}` : 'is unclear'}</b>: {flow.why}</span>
  </button>
) : null;

const sign = (b: Bar) => b.absorbed ? (b.absorbed > 0 ? 'Heavy selling absorbed' : 'Heavy buying absorbed')
  : b.diverged ? (b.diverged > 0 ? 'New low, no new selling' : 'New high, no new buying') : '';

/** Price, delta per candle and running delta, on one time axis. */
const Chart: React.FC<{ d: FlowData; ranges: Range[] }> = ({ d, ranges }) => {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(700);
  const [on, setOn] = useState<number | null>(null);
  useEffect(() => {
    const o = new ResizeObserver(([e]) => setW(Math.max(260, e.contentRect.width)));
    o.observe(box.current!);
    return () => o.disconnect();
  }, []);
  const H = 392, P = [16, 220], D = [244, 314], C = [332, 368], right = 64, n = d.bars.length, step = (w - right) / n, wide = Math.max(2, step * 0.62);
  const g = useMemo(() => {
    const hi = Math.max(...d.bars.map((b) => b.h)), lo = Math.min(...d.bars.map((b) => b.l)), room = (hi - lo) * 0.08 || 1;
    // A level far outside the candles would squash them, so it's only drawn when it's close.
    const levels = ranges.flatMap((r) => [{ v: r.high, name: `${r.hours}h high` }, { v: r.low, name: `${r.hours}h low` }]).filter((x) => x.v < hi + (hi - lo) * 0.35 && x.v > lo - (hi - lo) * 0.35);
    const top = Math.max(hi, ...levels.map((x) => x.v)) + room, bottom = Math.min(lo, ...levels.map((x) => x.v)) - room;
    const most = Math.max(...d.bars.map((b) => Math.abs(b.delta))) || 1, c = d.bars.map((b) => b.cvd), cTop = Math.max(0, ...c), cLow = Math.min(0, ...c);
    return { levels, most, y: (v: number) => P[0] + ((top - v) / (top - bottom)) * (P[1] - P[0]), dy: (v: number) => (D[0] + D[1]) / 2 - (v / most) * (D[1] - D[0]) / 2,
      cy: (v: number) => C[0] + ((cTop - v) / (cTop - cLow || 1)) * (C[1] - C[0]) };
  }, [d, ranges]);   // eslint-disable-line react-hooks/exhaustive-deps
  const x = (i: number) => (i + 0.5) * step;
  const move = (e: React.PointerEvent) => {
    const i = Math.floor((e.clientX - box.current!.getBoundingClientRect().left) / step);
    setOn(i >= 0 && i < n ? i : null);
  };
  const time = (t: number) => clock(new Date(t * 1000).toISOString());
  const every = Math.ceil(n / Math.max(3, Math.floor((w - right) / 90)));
  const b = on === null ? null : d.bars[on];
  // Labels of levels that sit on top of each other are moved apart.
  const tags = [...g.levels].sort((a, z) => z.v - a.v).map((l) => ({ ...l, at: g.y(l.v) }));
  tags.forEach((t, i) => { if (i && t.at - tags[i - 1].at < 12) t.at = tags[i - 1].at + 12; });
  return (
    <div ref={box} className="relative select-none" style={{ touchAction: 'pan-y' }} onPointerMove={move} onPointerDown={move} onPointerLeave={() => setOn(null)}>
      <svg width={w} height={H} className="block" role="img" aria-label={`${nice(d.symbol)}: ${n} candles with delta. Last hour ${d.hour ?? 0}% net ${(d.hour ?? 0) >= 0 ? 'buying' : 'selling'}.`}>
        {b && <rect x={on! * step} y={P[0]} width={step} height={C[1] - P[0]} fill="#fff" opacity=".06" />}
        {g.levels.map((l) => <line key={l.name} x1={0} x2={w - right} y1={g.y(l.v)} y2={g.y(l.v)} stroke="#3b82f6" strokeDasharray="5 4" opacity=".75" />)}
        {tags.map((l) => <text key={l.name} x={w - right + 6} y={l.at + 4} fontSize="11" fill="#a0a0b0">{l.name}</text>)}
        {d.bars.map((k, i) => {
          const up = k.c >= k.o, col = up ? UP : DOWN;
          return (
            <g key={k.t} opacity={i === n - 1 && !d.stale ? 0.6 : 1}>
              <line x1={x(i)} x2={x(i)} y1={g.y(k.h)} y2={g.y(k.l)} stroke={col} strokeWidth="1" />
              <rect x={x(i) - wide / 2} width={wide} y={g.y(Math.max(k.o, k.c))} height={Math.max(1, Math.abs(g.y(k.o) - g.y(k.c)))} fill={up ? 'none' : col} stroke={col} strokeWidth="1" />
              <rect x={x(i) - wide / 2} width={wide} y={Math.min(g.dy(0), g.dy(k.delta))} height={Math.max(0.5, Math.abs(g.dy(k.delta) - g.dy(0)))} rx="1" fill={k.delta >= 0 ? UP : DOWN} />
              {k.absorbed !== 0 && <path d={`M${x(i)} ${(k.absorbed > 0 ? g.y(k.l) + 5 : g.y(k.h) - 15)}l5 5l-5 5l-5 -5z`} fill={GOLD} />}
              {!k.absorbed && k.diverged !== 0 && <path d={k.diverged > 0 ? `M${x(i)} ${g.y(k.l) + 5}l5 9h-10z` : `M${x(i)} ${g.y(k.h) - 5}l5 -9h-10z`} fill={LINE} />}
            </g>
          );
        })}
        <line x1={0} x2={w - right} y1={g.dy(0)} y2={g.dy(0)} stroke="#4b4b5f" />
        <line x1={0} x2={w - right} y1={g.cy(0)} y2={g.cy(0)} stroke="#4b4b5f" strokeDasharray="2 3" />
        <polyline points={d.bars.map((k, i) => `${x(i)},${g.cy(k.cvd)}`).join(' ')} fill="none" stroke={LINE} strokeWidth="2" strokeLinejoin="round" />
        <text x={w - right + 6} y={g.dy(0) + 4} fontSize="11" fill="#a0a0b0">Delta</text>
        <text x={w - right + 6} y={(C[0] + C[1]) / 2 + 4} fontSize="11" fill="#a0a0b0">Running</text>
        {d.bars.map((k, i) => i % every === 0 && <text key={k.t} x={Math.max(28, x(i))} y={H - 6} fontSize="11" fill="#a0a0b0" textAnchor="middle">{time(k.t)}</text>)}
      </svg>
      {b && (
        <div className="absolute top-1 z-10 pointer-events-none rounded-lg border border-trade-border bg-trade-card/95 px-3 py-2 text-xs text-text-secondary whitespace-nowrap"
          style={on! > n / 2 ? { left: 4 } : { right: right + 4 }}>
          <p className="text-text-primary font-semibold">{time(b.t)}, close {quote(d.symbol, b.c)}</p>
          <p>Delta <span className="font-mono text-text-primary">{b.delta > 0 ? '+' : ''}{num(b.delta, d.real ? 1 : 0)}</span> ({Math.abs(b.net)}% net {b.net >= 0 ? 'buying' : 'selling'})</p>
          <p>{d.real ? 'Volume' : 'Quotes'} <span className="font-mono text-text-primary">{num(b.volume, d.real ? 1 : 0)}</span></p>
          {sign(b) && <p className="text-text-primary">{sign(b)}</p>}
        </div>
      )}
    </div>
  );
};

export const FlowCard: React.FC<{ symbols: string[]; symbol: string; onSymbol: (s: string) => void; ranges: Range[] }> = ({ symbols, symbol, onSymbol, ranges }) => {
  const [minutes, setMinutes] = useState(15);
  const [d, setD] = useState<FlowData | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const key = `flow ${symbol} ${minutes}`;
    setError('');
    if (kept.has(key)) setD(kept.get(key));
    return every(async (wanted) => {
      try { const r = await desk.flow(symbol, minutes); kept.set(key, r.data); if (wanted()) { setD(r.data); setError(''); } }
      catch (e) { if (wanted()) { setD(null); setError(problem(e, 'Order flow could not be read')); } }
    }, 15000);
  }, [symbol, minutes]);
  const shown = d && d.symbol === symbol && d.minutes === minutes ? d : null;
  const last = shown ? [...shown.bars].reverse().find((b) => sign(b)) : undefined;
  const pill = (active: boolean) => `px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${active ? 'bg-trade-blue/20 text-text-primary' : 'text-text-secondary hover:text-text-primary'}`;
  return (
    <div id="flow" className="scroll-mt-24"><Card title="Order flow" icon={Activity}>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div className="flex flex-wrap gap-1">{symbols.map((s) => <button key={s} type="button" aria-pressed={s === symbol} className={pill(s === symbol)} onClick={() => onSymbol(s)}>{nice(s)}</button>)}</div>
        <div className="flex gap-1">{[5, 15].map((m) => <button key={m} type="button" aria-pressed={m === minutes} className={pill(m === minutes)} onClick={() => setMinutes(m)}>{m} min</button>)}</div>
      </div>
      {!shown ? (error ? <p className="text-sm text-text-secondary py-8">{error}</p> : <div className="skeleton h-96" />) : (
        <>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3 text-sm">
            <span className={shown.real ? 'badge-green' : 'badge-yellow'}>{shown.real ? 'Real, from Binance' : 'Estimate from MT5'}</span>
            {shown.stale ? <span className="text-text-secondary">Market closed</span> : shown.hour !== null && (
              <span className="flex items-center gap-2 text-text-secondary">Last hour
                <span className="relative w-28 h-1.5 rounded-full bg-trade-border" aria-hidden="true"><span className="absolute left-1/2 -top-1 h-3.5 w-px bg-text-tertiary" />
                  <span className={`absolute h-1.5 rounded-full transition-all duration-700 ${shown.hour >= 0 ? 'bg-trade-green' : 'bg-trade-red'}`} style={{ left: `${50 + Math.min(0, shown.hour) / 2}%`, width: `${Math.abs(shown.hour) / 2}%` }} /></span>
                <span className="text-text-primary">{Math.abs(shown.hour)}% net {shown.hour >= 0 ? 'buying' : 'selling'}</span></span>
            )}
            {last && <span className="text-text-secondary">Last sign: <span className="text-text-primary">{sign(last).toLowerCase()}</span> at {clock(new Date(last.t * 1000).toISOString())}</span>}
          </div>
          <Chart d={shown} ranges={ranges} />
          <div className="flex flex-wrap gap-x-5 gap-y-1.5 mt-3 text-xs text-text-secondary">
            <span><svg width="11" height="11" className="inline mr-1.5"><path d="M5.5 0l5 5.5l-5 5.5l-5 -5.5z" fill={GOLD} /></svg>Absorption: heavy selling (or buying) that didn't move the price</span>
            <span><svg width="11" height="10" className="inline mr-1.5"><path d="M5.5 0l5 10h-10z" fill={LINE} /></svg>Divergence: a new low (or high) that delta doesn't confirm</span>
          </div>
        </>
      )}
      <p className="text-xs text-text-secondary mt-4 pt-4 border-t border-trade-border">
        {shown && !shown.real && <>There's no free source of real buying and selling for {symbol === 'BTCUSD' ? 'this right now' : nice(symbol)}, so this is worked out from how the price moves in MT5. Treat it as a hint.{' '}
          {shown.check ? `On Bitcoin, where it can be checked, it picked the right side in ${shown.check.same}% of the last ${shown.check.candles} candles. The candle's colour alone got ${shown.check.colour}%, and guessing gets 50%. ` : 'In a check on Bitcoin trades it picked the right side about 2 times in 3, no better than the candle\'s colour. '}</>}
        In testing on Bitcoin since 2022, Candle Range trades that agreed with order flow did no better than the others. Use it to read the chart, and tag your trades so the journal shows if your own reading adds something.
      </p>
    </Card></div>
  );
};
