import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CandlestickSeries, ColorType, HistogramSeries, LineSeries, LineStyle, createChart, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type ISeriesMarkersPluginApi, type SeriesMarker, type Time, type UTCTimestamp,
} from 'lightweight-charts';
import { ArrowDown, ArrowUp, Layers, Maximize2, Minimize2, Minus, Target } from 'lucide-react';
import { desk, kept } from '../api/client';
import { Num, countdown, every, useNow } from '../components/life';
import { ema } from '../lib/ta';
import { DrawingBar, DrawingLayer, useDrawings } from './chart/Drawings';
import { Card, clock, local, nice, num, problem, quote, signed } from './desk/shared';
import type { Range } from './desk/shared';

interface Setup { t: number; side: 'BUY' | 'SELL'; hours: number; entry: number; stop: number; target: number; r: number | null; end: 'target' | 'stop' | 'time' | 'open' }
interface Level { kind: string; name: string; side: 'above' | 'below'; price: number; swept: number | null; chance: number | null }
interface Smc { levels: Level[]; lean: { side: 'UP' | 'DOWN' | null; reasons: { vote: number; text: string }[]; record: { n: number; right: number; rose: number; from: string } | null } }
interface ChartData {
  symbol: string; minutes: number; digits: number; stale: boolean; candles: [number, number, number, number, number][];
  flow_loading?: boolean; flow: { real: boolean; bars: [number, number, number, number, number][] } | null; ranges: Range[]; setups: Setup[]; smc: Smc | null;
  open: { side: 'BUY' | 'SELL'; lots: number; entry: number; stop: number | null; target: number | null; profit: number }[];
  trades: { side: 'BUY' | 'SELL'; lots: number; entry: number; exit: number | null; opened: string; closed: string | null; profit: number; r: number | null }[];
}

const SYMBOLS = ['XAUUSD', 'XAGUSD', 'BTCUSD', 'USA100', 'USDJPY'];
const FRAMES: [number, string][] = [[5, '5m'], [15, '15m'], [60, '1h'], [240, '4h'], [1440, '1D']];
const UP = '#00e676', DOWN = '#ff3d57', BLUE = '#3b82f6', VIOLET = '#a78bfa', GOLD = '#fbbf24', GREY = '#a0a0b0';
const LAYERS = [
  { key: 'range', name: 'Candle Range', about: 'High and low of the last closed 4h and 1h candle', color: BLUE },
  { key: 'past', name: 'Past setups', about: 'Finished 4h Candle Range setups and how each one ended', color: GREY },
  { key: 'levels', name: 'Sweep levels', about: 'Where stops are likely waiting (SMC calls it liquidity)', color: GOLD },
  { key: 'flow', name: 'Order flow', about: 'Delta per candle, absorption and divergence', color: VIOLET },
  { key: 'mine', name: 'My trades', about: 'Trades you placed by hand', color: '#fff' },
  { key: 'averages', name: 'Averages', about: 'EMA 20, 50 and 200', color: '#22d3ee' },
] as const;
type Layer = (typeof LAYERS)[number]['key'];
const DEFAULTS: Record<Layer, boolean> = { range: true, past: false, levels: true, flow: true, mine: true, averages: false };

const recall = <T extends object>(key: string, base: T): T => {
  try { return { ...base, ...JSON.parse(localStorage.getItem(key) || '{}') }; } catch { return base; }
};
// The library draws every time as if it were UTC, so times are moved to your own clock first. Daily candles keep their date.
const shift = (t: number, minutes: number) => (minutes === 1440 ? t : t - new Date(t * 1000).getTimezoneOffset() * 60) as UTCTimestamp;

const Pill: React.FC<{ on: boolean; onClick: () => void; children: React.ReactNode; title?: string }> = ({ on, onClick, children, title }) => (
  <button type="button" aria-pressed={on} onClick={onClick} title={title}
    className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${on ? 'bg-trade-blue/20 text-text-primary' : 'text-text-secondary hover:text-text-primary'}`}>{children}</button>
);

const Lean: React.FC<{ lean: Smc['lean'] }> = ({ lean }) => {
  const icon = (v: number) => (v > 0 ? <ArrowUp className="w-4 h-4 text-trade-green shrink-0" /> : v < 0 ? <ArrowDown className="w-4 h-4 text-trade-red shrink-0" /> : <Minus className="w-4 h-4 text-text-tertiary shrink-0" />);
  return (
    <Card title="Market lean" icon={lean.side === 'DOWN' ? ArrowDown : lean.side === 'UP' ? ArrowUp : Minus}>
      <p className={`text-2xl font-bold ${lean.side === 'UP' ? 'text-trade-green' : lean.side === 'DOWN' ? 'text-trade-red' : 'text-text-primary'}`}>
        {lean.side === 'UP' ? 'Leans up' : lean.side === 'DOWN' ? 'Leans down' : 'No clear lean'}</p>
      <ul className="mt-3 space-y-2.5 text-sm text-text-secondary">
        {lean.reasons.map((r) => <li key={r.text} className="flex gap-2">{icon(r.vote)}<span>{r.text}</span></li>)}
      </ul>
      {lean.record && (
        <p className="text-xs text-text-secondary mt-4 pt-3 border-t border-trade-border">
          On this market a lean was right <b className="text-text-primary">{lean.record.right}% of the time</b> after 8 hours ({lean.record.n} times since {new Date(lean.record.from).toLocaleDateString([], { month: 'short', year: 'numeric' })}).
          {Math.abs(lean.record.right - 50) <= 5 ? ' That is a coin flip, so don\'t trade on it alone.' : ' Past results don\'t promise the next one.'}
        </p>
      )}
    </Card>
  );
};

const Levels: React.FC<{ levels: Level[]; symbol: string; now: number }> = ({ levels, symbol, now }) => {
  const row = (x: Level) => (
    <li key={x.name + x.price} className="flex items-center justify-between gap-3 py-2">
      <span className="min-w-0"><span className="block text-text-primary">{x.name}</span><span className="block font-mono text-xs text-text-secondary">{quote(symbol, x.price)}</span></span>
      {x.swept ? <span className="badge-yellow whitespace-nowrap">Swept {clock(new Date(x.swept * 1000).toISOString())}</span> : (
        <span className="flex items-center gap-2 text-xs text-text-secondary whitespace-nowrap"><span className="w-14 h-1.5 rounded-full bg-trade-border overflow-hidden"><span className="block h-full bg-trade-yellow" style={{ width: `${x.chance}%` }} /></span>
          <span className="font-mono w-9 text-right text-text-primary">{x.chance! < 1 ? '<1' : x.chance}%</span></span>
      )}
    </li>
  );
  const top = levels.filter((x) => x.side === 'above'), low = levels.filter((x) => x.side === 'below');
  return (
    <Card title="Likely sweeps" icon={Layers}>
      <div className="text-sm">
        <ul className="divide-y divide-trade-border">{top.length ? top.map(row) : <li className="py-2 text-text-secondary">Nothing left above</li>}</ul>
        <p className="my-1 py-2 border-y border-trade-blue/40 flex justify-between font-semibold text-text-primary"><span>Price now</span><span className="font-mono"><Num value={now} show={(n) => quote(symbol, n)} flash /></span></p>
        <ul className="divide-y divide-trade-border">{low.length ? low.map(row) : <li className="py-2 text-text-secondary">Nothing left below</li>}</ul>
      </div>
      <p className="text-xs text-text-secondary mt-3 pt-3 border-t border-trade-border">Traders often leave stops just beyond these prices. The % is how often price travelled that far within 8 hours in the past. It says how likely a visit is, not that price will turn there.</p>
    </Card>
  );
};

const Chart: React.FC = () => {
  const [pick, setPick] = useState(() => recall('tf-chart', { symbol: 'XAUUSD', minutes: 15 }));
  const [on, setOn] = useState(() => recall('tf-chart-layers', DEFAULTS));
  const [data, setData] = useState<ChartData | null>(null);
  const [live, setLive] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [hover, setHover] = useState<number | null>(null);
  const [stage, setStage] = useState<{ chart: IChartApi; series: ISeriesApi<any> } | null>(null);      // for the drawings
  const now = useNow();
  const read = useRef(Date.now());

  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const s = useRef<Record<string, ISeriesApi<any>>>({});
  const marks = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const lines = useRef<IPriceLine[]>([]);
  const fitted = useRef('');

  // Full screen: the chart with its drawing tools and layers. Browsers that can't do it (iPhone) get a chart that fills the window.
  const panel = useRef<HTMLElement>(null);
  const [full, setFull] = useState(false);
  const toggleFull = () => {
    if (full) { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); setFull(false); return; }
    setFull(true);
    panel.current?.requestFullscreen?.().catch(() => { /* it still fills the window */ });
  };
  useEffect(() => {
    if (!full) return;
    const change = () => { if (!document.fullscreenElement) setFull(false); };
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.fullscreenElement) setFull(false); };
    document.addEventListener('fullscreenchange', change);
    window.addEventListener('keydown', key);
    document.body.style.overflow = 'hidden';
    return () => { document.removeEventListener('fullscreenchange', change); window.removeEventListener('keydown', key); document.body.style.overflow = ''; };
  }, [full]);

  const { symbol, minutes } = pick;
  const drawings = useDrawings(symbol);
  const shown = data && data.symbol === symbol && data.minutes === minutes ? data : null;
  useEffect(() => { localStorage.setItem('tf-chart', JSON.stringify(pick)); }, [pick]);
  useEffect(() => { localStorage.setItem('tf-chart-layers', JSON.stringify(on)); }, [on]);

  useEffect(() => {
    const key = `chart ${symbol} ${minutes}`, last = kept.get(key);
    setError('');
    setLive(null);
    if (last && Date.now() - last.read < 300000) { read.current = last.read; setData(last.data); }     // the new one is on its way
    return every(async (wanted) => {
      try { const r = await desk.chart(symbol, minutes); kept.set(key, { data: r.data, read: Date.now() }); if (wanted()) { read.current = Date.now(); setData(r.data); setError(''); } }
      catch (e) { if (wanted()) setError(problem(e, 'The chart could not load. Is the backend running?')); }
    }, 20000);
  }, [symbol, minutes]);
  useEffect(() => {
    return every(async (wanted) => { const p = (await desk.live()).data.prices[symbol]; if (wanted() && p) setLive(p); }, 3000);
  }, [symbol]);

  // One chart for the life of the page.
  useEffect(() => {
    const c = createChart(box.current!, {
      autoSize: true, layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: GREY, fontFamily: 'Inter, sans-serif', panes: { separatorColor: '#1f1f2e', enableResize: false } },
      grid: { vertLines: { color: '#ffffff0a' }, horzLines: { color: '#ffffff0a' } }, rightPriceScale: { borderColor: '#1f1f2e' },
      timeScale: { timeVisible: true, secondsVisible: false, borderColor: '#1f1f2e', rightOffset: 12 }, crosshair: { mode: 0 },
    });
    const quiet = { lineWidth: 1 as const, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false };
    s.current = {
      candles: c.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, borderVisible: false, wickUpColor: UP, wickDownColor: DOWN }),
      a20: c.addSeries(LineSeries, { ...quiet, color: GOLD }), a50: c.addSeries(LineSeries, { ...quiet, color: '#22d3ee' }), a200: c.addSeries(LineSeries, { ...quiet, lineWidth: 2, color: VIOLET }),
      delta: c.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false, priceFormat: { type: 'volume' } }, 1),
      cvd: c.addSeries(LineSeries, { ...quiet, color: VIOLET, lineWidth: 2, priceScaleId: 'cvd' }, 1),
    };
    marks.current = createSeriesMarkers(s.current.candles, []);
    c.subscribeCrosshairMove((e) => setHover(e.time ? (e.time as number) : null));
    chart.current = c;
    setStage({ chart: c, series: s.current.candles });
    return () => { setStage(null); c.remove(); chart.current = null; };
  }, []);

  const times = useMemo(() => shown?.candles.map((c) => shift(c[0], minutes)) ?? [], [shown, minutes]);

  // Data and layers.
  useEffect(() => {
    if (!chart.current) return;
    const { candles, a20, a50, a200, delta, cvd } = s.current;
    lines.current.forEach((l) => candles.removePriceLine(l));
    lines.current = [];
    if (!shown) { [candles, a20, a50, a200, delta, cvd].forEach((x) => x.setData([])); marks.current?.setMarkers([]); return; }
    candles.applyOptions({ priceFormat: { type: 'price', precision: shown.digits, minMove: 10 ** -shown.digits } });
    candles.setData(shown.candles.map((c, i) => ({ time: times[i], open: c[1], high: c[2], low: c[3], close: c[4] })));
    const closes = shown.candles.map((c) => c[4]);
    ([[a20, 20], [a50, 50], [a200, 200]] as const).forEach(([line, n]) => line.setData(on.averages
      ? ema(closes, n).flatMap((v, i) => (v === null || Number.isNaN(v) ? [] : [{ time: times[i], value: v }])) : []));

    const has = new Set<number>(times as number[]);
    const flow = on.flow && shown.flow ? shown.flow.bars.map((b) => ({ ...b, at: shift(b[0], minutes) })).filter((b) => has.has(b.at)) : [];
    delta.setData(flow.map((b) => ({ time: b.at, value: b[1], color: b[1] >= 0 ? `${UP}cc` : `${DOWN}cc` })));
    let sum = 0;
    cvd.setData(flow.map((b) => ({ time: b.at, value: (sum += b[1]) })));
    chart.current.panes()[1]?.setHeight(flow.length ? 110 : 1);

    // The candle that holds a moment: markers have to sit on one.
    const on_ = (utc: number) => {
      const t = shift(utc, minutes) as number;
      if (!times.length || t < (times[0] as number)) return null;
      let lo = 0, hi = times.length - 1;
      while (lo < hi) { const m = (lo + hi + 1) >> 1; if ((times[m] as number) <= t) lo = m; else hi = m - 1; }
      return times[lo];
    };
    const list: SeriesMarker<Time>[] = [];
    const add = (utc: number, m: Omit<SeriesMarker<Time>, 'time'>) => { const time = on_(utc); if (time !== null) list.push({ ...m, time } as SeriesMarker<Time>); };
    for (const b of flow) {
      if (b[3]) list.push({ time: b.at, position: b[3] > 0 ? 'belowBar' : 'aboveBar', shape: 'square', color: GOLD, size: 0.6 });
      else if (b[4]) list.push({ time: b.at, position: b[4] > 0 ? 'belowBar' : 'aboveBar', shape: 'circle', color: VIOLET, size: 0.5 });
    }
    if (on.past) for (const x of shown.setups) add(x.t, { position: x.side === 'BUY' ? 'belowBar' : 'aboveBar', shape: x.side === 'BUY' ? 'arrowUp' : 'arrowDown', color: x.r === null ? GREY : x.r > 0 ? UP : DOWN,
      text: x.r === null ? `${x.side.toLowerCase()}, still open` : `${x.side.toLowerCase()} ${signed(x.r)}R` });
    if (on.mine) for (const x of shown.trades) {
      add(local(x.opened).getTime() / 1000, { position: x.side === 'BUY' ? 'belowBar' : 'aboveBar', shape: x.side === 'BUY' ? 'arrowUp' : 'arrowDown', color: '#fff', text: x.closed ? `My ${x.side.toLowerCase()} ${x.lots}` : '' });
      if (x.closed) add(local(x.closed).getTime() / 1000, { position: 'aboveBar', shape: 'circle', color: x.profit >= 0 ? UP : DOWN, text: x.r !== null ? `${signed(x.r)}R` : signed(x.profit) });
    }
    marks.current?.setMarkers(list.sort((a, b) => (a.time as number) - (b.time as number)));

    const small = box.current!.clientWidth < 600;
    const line = (price: number | null, color: string, title: string, lineStyle = LineStyle.Dashed, lineWidth: 1 | 2 = 1) => { if (price) lines.current.push(candles.createPriceLine({ price, color, title, lineStyle, lineWidth, axisLabelVisible: true })); };
    if (on.range) shown.ranges.forEach((r) => { line(r.high, BLUE, `${r.hours}h high`, r.hours === 4 ? LineStyle.Solid : LineStyle.Dashed); line(r.low, BLUE, `${r.hours}h low`, r.hours === 4 ? LineStyle.Solid : LineStyle.Dashed); });
    if (on.levels) shown.smc?.levels.filter((x) => x.swept || x.chance! >= 5).forEach((x) => line(x.price, GOLD, small ? (x.swept ? 'swept' : `${x.chance}%`) : x.swept ? `${x.name}, swept` : `${x.name} ${x.chance}%`, LineStyle.Dotted));
    if (on.mine) shown.open.forEach((x) => { line(x.entry, '#ffffff', small ? 'mine' : `My ${x.side.toLowerCase()} ${x.lots}`, LineStyle.Solid, 2); line(x.stop, DOWN, small ? 'stop' : 'My stop'); line(x.target, UP, small ? 'target' : 'My target'); });

    const key = `${symbol}-${minutes}`;
    if (fitted.current !== key && times.length) {
      fitted.current = key;
      chart.current.priceScale('right').applyOptions({ autoScale: true });
      chart.current.timeScale().setVisibleLogicalRange({ from: times.length - (small ? 55 : 130), to: times.length + (small ? 14 : 18) });
    }
  }, [shown, on, times, symbol, minutes]);

  // The newest candle follows the live price between two loads.
  const last = shown?.candles[shown.candles.length - 1];
  useEffect(() => {
    if (!last || !live || !times.length || shown?.stale) return;
    s.current.candles?.update({ time: times[times.length - 1], open: last[1], high: Math.max(last[2], live), low: Math.min(last[3], live), close: live });
  }, [live, last, times, shown]);

  const at = hover === null ? -1 : (times as number[]).indexOf(hover);
  const bar = shown && at >= 0 ? shown.candles[at] : null;
  const flowBar = shown?.flow && bar ? shown.flow.bars.find((b) => b[0] === bar[0]) : undefined;
  const price = live ?? last?.[4] ?? 0;
  const done = shown?.setups.filter((x) => x.r !== null) ?? [];
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl sm:text-4xl font-bold text-text-primary">Live <span className="gradient-text">charts</span></h1>
        <p className="text-sm text-text-secondary mt-1.5">Candle Range, order flow and likely sweeps on one chart. Switch off what you don't need.</p>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_21rem] gap-5 items-start tf-in">
        <section ref={panel} className={full ? 'tf-full' : 'glass p-3 sm:p-5 min-w-0'}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1">{SYMBOLS.map((x) => <Pill key={x} on={x === symbol} onClick={() => setPick({ ...pick, symbol: x })}>{nice(x)}</Pill>)}</div>
            <div className="flex gap-1">{FRAMES.map(([m, name]) => <Pill key={m} on={m === minutes} onClick={() => setPick({ ...pick, minutes: m })}>{name}</Pill>)}
              <button type="button" onClick={toggleFull} aria-pressed={full} title={full ? 'Close full screen (Esc)' : 'Full screen'} aria-label={full ? 'Close full screen' : 'Full screen'}
                className="ml-1 px-2 rounded-lg flex items-center gap-1.5 text-xs font-semibold text-text-secondary hover:text-text-primary hover:bg-trade-elevated transition-colors">
                {full ? <><Minimize2 className="w-4 h-4" />Close</> : <Maximize2 className="w-4 h-4" />}</button></div>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-2 mt-3 pt-3 border-t border-trade-border" role="group" aria-label="Layers">
            {LAYERS.map((l) => (
              <label key={l.key} title={l.about} className={`flex items-center gap-2 text-xs cursor-pointer transition-colors ${on[l.key] ? 'text-text-primary' : 'text-text-secondary'}`}>
                <input type="checkbox" className="sr-only peer" checked={on[l.key]} onChange={(e) => setOn({ ...on, [l.key]: e.target.checked })} />
                <span className="w-3.5 h-3.5 rounded border-2 peer-focus-visible:ring-2 ring-trade-blue" style={{ borderColor: l.color, background: on[l.key] ? l.color : 'transparent' }} />{l.name}
              </label>
            ))}
          </div>
          <DrawingBar store={drawings} ready={!!shown} />
          <div className="min-h-[2.5rem] mt-2 text-xs text-text-secondary flex flex-wrap items-center gap-x-4 gap-y-1 font-mono">
            {bar ? (<><span>O {quote(symbol, bar[1])}</span><span>H {quote(symbol, bar[2])}</span><span>L {quote(symbol, bar[3])}</span><span>C {quote(symbol, bar[4])}</span>
              {flowBar && <span className="font-sans">{Math.abs(flowBar[2])}% net {flowBar[2] >= 0 ? 'buying' : 'selling'}{flowBar[3] ? `, heavy ${flowBar[3] > 0 ? 'selling' : 'buying'} absorbed` : flowBar[4] ? `, new ${flowBar[4] > 0 ? 'low' : 'high'} without new ${flowBar[4] > 0 ? 'selling' : 'buying'}` : ''}</span>}</>
            ) : shown ? <span className="flex items-center gap-3 text-base text-text-primary font-bold">{nice(symbol)} <Num value={price} show={(n) => quote(symbol, n)} flash />{shown.stale && <span className="text-xs font-sans font-normal text-trade-yellow">Market closed</span>}</span> : null}
          </div>
          <div className={full ? 'relative flex-1 min-h-0' : 'relative'}>
            <div ref={box} className={full ? 'absolute inset-0' : 'w-full h-[430px] sm:h-[600px]'} role="img" aria-label={`${nice(symbol)} candles`} />
            {stage && shown && <DrawingLayer store={drawings} chart={stage.chart} series={stage.series} candles={shown.candles} minutes={minutes} />}
            {!shown && <div className="absolute inset-0 z-10 flex items-center justify-center text-sm text-text-secondary text-center p-6">{error || 'Loading the chart…'}</div>}
          </div>
          {shown && error && <p className="text-xs text-trade-yellow mt-2">Not updated: {error}</p>}
          <div className={full ? 'hidden' : 'text-xs text-text-secondary mt-3 space-y-1'}>
            {on.flow && (shown?.flow ? <p>Lower chart: buying minus selling per candle, the violet line adds it up. Gold square = absorption, violet dot = divergence. {shown.flow.real ? 'Real numbers from Binance.' : 'An estimate from MT5, about as good as the candle\'s colour.'}</p>
              : minutes > 60 ? <p>Order flow is shown on the 5m, 15m and 1h charts.</p> : shown && <p>{shown.flow_loading ? 'Order flow is still loading from MT5. It appears by itself.' : 'No order flow for this market right now.'}</p>)}
            {on.past && done.length > 0 && <p>Past setups on this chart: {done.filter((x) => x.r! > 0).length} of {done.length} made money, {signed(done.reduce((a, x) => a + x.r!, 0))}R in all, spread included. This is only the last week or so. The long test found no edge in the bare rules.</p>}
          </div>
        </section>
        <div className="space-y-5 min-w-0">
          {shown?.smc && <><Lean lean={shown.smc.lean} /><Levels levels={shown.smc.levels} symbol={symbol} now={price} /></>}
          {shown && shown.ranges.length > 0 && (
            <Card title="Candle Range now" icon={Target} right={<Link to="/" className="text-xs text-trade-blue font-semibold">Lot size</Link>}>
              <ul className="space-y-3 text-sm">{shown.ranges.map((r) => {
                const side = live && r.state !== 'NO_TRADE' ? (live > r.high ? 'above the high' : live < r.low ? 'below the low' : 'inside the range') : r.state === 'NO_TRADE' ? 'both sides taken, no trade' : 'inside the range';
                return <li key={r.hours}><p className="flex justify-between"><span className="text-text-primary"><b className="font-mono mr-2">{r.hours}h</b>Price is {side}</span></p>
                  <p className="text-xs text-text-secondary mt-0.5 font-mono">Closes in {countdown(Math.max(0, r.closes_in - (now - read.current) / 1000))}</p>
                  {r.setup && !r.setup.done && <p className={`text-xs mt-1 ${r.setup.side === 'BUY' ? 'text-trade-green' : 'text-trade-red'}`}>Finished {r.setup.side.toLowerCase()} setup: stop {quote(symbol, r.setup.sl)}, target {quote(symbol, r.setup.target)}</p>}</li>;
              })}</ul>
            </Card>
          )}
          {shown && shown.open.length > 0 && <Card title="Your open trades" icon={Target}><ul className="space-y-2 text-sm">{shown.open.map((x, i) => <li key={i} className="flex justify-between"><span className="text-text-primary">{x.side === 'BUY' ? 'Buy' : 'Sell'} {num(x.lots)} at {quote(symbol, x.entry)}{!x.stop && <span className="text-trade-red"> no stop!</span>}</span><span className={`font-mono ${x.profit >= 0 ? 'text-trade-green' : 'text-trade-red'}`}>{signed(x.profit)}</span></li>)}</ul></Card>}
        </div>
      </div>
    </div>
  );
};

export default Chart;
