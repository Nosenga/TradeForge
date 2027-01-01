import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import toast from 'react-hot-toast';
import {
  CandlestickSeries, LineSeries, LineStyle, TickMarkType, createChart, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type ISeriesMarkersPluginApi, type SeriesMarker, type Time,
} from 'lightweight-charts';
import { ArrowLeft, FastForward, Flag, ListChecks, Maximize2, Minimize2, Pause, Play, SkipForward, Target } from 'lucide-react';
import { desk } from '../../api/client';
import { Loading } from '../../components/life';
import { ema } from '../../lib/ta';
import { BLUE, DOWN, FRAMES, GOLD, LOOK, Pill, UP, VIOLET, recall, shift, useFull } from '../chart/common';
import { DrawingBar, DrawingLayer, useDrawings } from '../chart/Drawings';
import { isTrade } from '../chart/drawing';
import { Card, nice, num, problem, quote, signed, tone } from '../desk/shared';
import Ticket, { type Order } from './Ticket';
import TradeList from './TradeList';
import { advance, atr, closeHalf, done, ends, grow, leave, marketExit, place, rangeSetup, type Candle, type PracticeTrade, type Step } from './engine';
import { drawingsOf, moment, money, type Loaded, type Replay } from './types';

type Until = 'candle' | 'step' | 'setup';
const SPEEDS = [1, 2, 5, 12];
const LAYERS = [{ key: 'range', name: 'Candle Range', about: 'High and low of the last closed 4h and 1h candle', color: BLUE }, { key: 'averages', name: 'Averages', about: 'EMA 20, 50 and 200', color: '#22d3ee' }] as const;
const active = (list: PracticeTrade[]) => list.find((t) => t.status === 'WAITING' || t.status === 'OPEN') ?? null;

/** What has happened so far. It lives outside React's state because it changes up to twelve times a second. */
class Tape {
  steps: Step[] = [];
  pos = 0;
  more: boolean;
  private lists = new Map<number, { list: Candle[]; pos: number }>();
  private base: number;
  private loaded: Loaded;
  constructor(loaded: Loaded, base: number) { this.loaded = loaded; this.base = base; this.steps = loaded.ahead; this.more = loaded.more; }
  /** The newest step that has closed. */
  get now(): Step { return (this.pos ? this.steps[this.pos - 1] : this.loaded.now ?? this.steps[0]); }
  get at() { return this.now[0] + this.base * 60; }
  /** The candles of one timeframe up to now. The last one may still be open. */
  candles(minutes: number) {
    let x = this.lists.get(minutes);
    if (!x) this.lists.set(minutes, x = { list: [...this.loaded.history[minutes]], pos: 0 });
    while (x.pos < this.pos) grow(x.list, this.steps[x.pos++], minutes);
    return x.list;
  }
  closed(minutes: number) {
    const all = this.candles(minutes);
    return ends(this.now, this.base, minutes) ? all : all.slice(0, -1);
  }
  /** The 4h setup of the last two finished candles, as long as price hasn't reached its stop or target since. */
  setup() {
    const four = this.closed(240), s = rangeSetup(four.slice(-2), 0.1 * atr(this.closed(15)));
    if (!s) return null;
    const c = four[four.length - 1][4];
    if (Math.abs(s.target - c) < 0.5 * Math.abs(c - s.stop)) return null;             // too little left to win, the lab and the alerts skip these too
    const all = this.candles(240), open = all.length > four.length ? all[all.length - 1] : null;
    return open && (s.side === 'BUY' ? open[3] <= s.stop || open[2] >= s.target : open[2] >= s.stop || open[3] <= s.target) ? null : s;
  }
}

const Session: React.FC<{ replay: Replay; onLeave: (r: Replay) => void }> = ({ replay, onLeave }) => {
  const { symbol, base, id } = replay;
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let gone = false;
    desk.replayCandles(symbol, base, replay.at).then((r) => { if (!gone) setLoaded(r.data); }).catch((e) => { if (!gone) setError(problem(e, 'The old candles could not load. Is the backend running?')); });
    return () => { gone = true; };
  }, [id]);                                                          // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <div className="glass p-6 text-sm text-text-secondary"><p className="text-trade-red">{error}</p><button type="button" className="btn-ghost mt-4" onClick={() => onLeave(replay)}>Back</button></div>;
  return loaded ? <Board replay={replay} loaded={loaded} onLeave={onLeave} /> : <Loading />;
};

const Board: React.FC<{ replay: Replay; loaded: Loaded; onLeave: (r: Replay) => void }> = ({ replay, loaded, onLeave }) => {
  const { symbol, base, id } = replay, { slip, digits } = loaded;
  const tape = useRef<Tape>(null as unknown as Tape);
  tape.current ??= new Tape(loaded, base);
  const [trades, setTradesState] = useState(replay.trades);
  const held = useRef(replay.trades);
  const [finished, setFinished] = useState(replay.finished);
  const [note, setNote] = useState(replay.note);
  const [, redraw] = useState(0);
  const frames = FRAMES.filter(([m]) => m >= base);
  const [view, setView] = useState(() => { const v = recall('tf-replay', { minutes: 15, speed: 1, whole: true, range: true, averages: false }); return v.minutes < base ? { ...v, minutes: base } : v; });
  const { minutes, speed, whole } = view;
  useEffect(() => { localStorage.setItem('tf-replay', JSON.stringify(view)); }, [view]);
  const [playing, setPlaying] = useState(false);
  const [busy, setBusy] = useState(false);
  const hide = replay.hide_date && !finished;
  const { panel, full, toggleFull } = useFull();
  const drawings = useDrawings(symbol, drawingsOf(id));

  // ------------------------------------------------------------------ saving: place and trades always go together
  const waiting = useRef<Record<string, unknown>>({}), timer = useRef(0), warned = useRef(false), sending = useRef<Promise<void>>(Promise.resolve());
  const flush = useCallback(() => {
    clearTimeout(timer.current);
    timer.current = 0;
    sending.current = sending.current.then(async () => {
      const what = waiting.current;
      if (!Object.keys(what).length) return;
      waiting.current = {};
      try { await desk.saveReplay(id, what); warned.current = false; }
      catch (e) {
        waiting.current = { ...what, ...waiting.current };
        if (!warned.current) toast.error(problem(e, 'Not saved yet. Is the backend running? It tries again with your next step.'));
        warned.current = true;
      }
    });
    return sending.current;
  }, [id]);
  const keep = useCallback((what: Record<string, unknown>) => {
    Object.assign(waiting.current, what);
    if (!timer.current) timer.current = window.setTimeout(flush, 1500);
  }, [flush]);
  useEffect(() => { window.addEventListener('pagehide', flush); return () => { window.removeEventListener('pagehide', flush); flush(); }; }, [flush]);

  const setTrades = useCallback((next: PracticeTrade[]) => { held.current = next; setTradesState(next); keep({ at: tape.current.at, trades: next }); }, [keep]);
  const change = (x: PracticeTrade) => setTrades(held.current.map((y) => (y.id === x.id ? x : y)));
  const tell = (t: PracticeTrade) => {
    if (t.status === 'OPEN') toast(`Filled at ${quote(symbol, t.entry!)}`);
    else if (t.status === 'CANCELLED') toast('Price jumped over your entry and your stop at once, so the order was cancelled.');
    else if (t.status === 'CLOSED') (t.r! > 0 ? toast.success : toast.error)(`${t.why === 'target' ? 'Target hit' : t.why === 'stop' ? 'Stop hit' : 'Closed'}: ${signed(t.r!)}R`);
  };

  // ------------------------------------------------------------------ moving on
  const loading = useRef<Promise<void> | null>(null);
  const loadMore = useCallback(() => {
    const t = tape.current;
    loading.current ??= desk.replayCandles(symbol, base, t.steps[t.steps.length - 1][0] + base * 60, true)
      .then((r) => { t.steps = [...t.steps, ...r.data.ahead]; t.more = r.data.more && r.data.ahead.length > 0; })
      .finally(() => { loading.current = null; });
    return loading.current;
  }, [symbol, base]);

  const moving = useRef(false);
  const go = useCallback(async (until: Until, frame: number) => {
    if (moving.current) return;
    moving.current = true;
    const t = tape.current;
    let event: PracticeTrade | null = null, over = false;
    try {
      for (;;) {
        if (t.pos >= t.steps.length) {
          if (!t.more) { over = true; break; }
          setBusy(true);
          await loadMore();
          continue;
        }
        const s = t.steps[t.pos++], mine = active(held.current);
        if (mine) {
          const next = advance(mine, s, slip);
          if (next !== mine) event = next;
        }
        if (event || until === 'step' || (until === 'candle' && ends(s, base, frame)) || (until === 'setup' && ends(s, base, 240) && t.setup())) break;
      }
      if (t.more && t.steps.length - t.pos < 600) loadMore().catch(() => { /* asked again when it is needed */ });
    } catch (e) {
      over = true;
      toast.error(problem(e, 'The next candles could not load. Is the backend running?'));
    } finally { moving.current = false; setBusy(false); }
    if (event) { change(event); tell(event); } else keep({ at: t.at, trades: held.current });
    if (event || over) setPlaying(false);
    if (over && !t.more) toast('This is the newest candle we have.', { id: 'newest' });
    redraw((n) => n + 1);
  }, [slip, base, loadMore, setTrades, keep]);                          // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!playing) return;
    const beat = setInterval(() => { if (!document.hidden) go(whole ? 'candle' : 'step', minutes); }, 1000 / speed);
    return () => clearInterval(beat);
  }, [playing, speed, whole, minutes, go]);
  useEffect(() => {
    if (finished) return;
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement, field = el.closest?.('input, select, textarea');
      if (field && !(field as HTMLInputElement).matches('[type=checkbox]')) return;
      if (e.key === 'ArrowRight') { e.preventDefault(); setPlaying(false); go(whole ? 'candle' : 'step', minutes); }
      else if (e.key === ' ' && !el.closest?.('button, a, input')) { e.preventDefault(); setPlaying((p) => !p); }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [finished, go, whole, minutes]);

  // ------------------------------------------------------------------ trades
  const t = tape.current, now = t.now, mine = active(trades), setup = t.setup();
  const made = done(trades), total = made.reduce((a, x) => a + x.r!, 0), balance = replay.balance + made.reduce((a, x) => a + money(x), 0), risk = Math.max(0, balance) * replay.risk_percent / 100;
  const order = (o: Order) => {
    const next = place({ ...o, id: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`, risk }, now, slip);
    setPlaying(false);
    setTrades([...held.current, next]);
    if (next.status === 'OPEN') tell(next);
  };
  const close = (x: PracticeTrade) => { const c = leave(x, marketExit(x.side, now, slip), 'hand', now[0]); change(c); tell(c); };
  const [sure, setSure] = useState(false);
  const finish = () => {
    if (mine && !sure) { setSure(true); return; }
    setPlaying(false);
    if (mine?.status === 'OPEN') close(mine);
    else if (mine) change({ ...mine, status: 'CANCELLED', closed: now[0] });
    setFinished(true);
    keep({ finished: true });
    flush();
  };
  const back = async () => { await flush(); onLeave({ ...replay, at: t.at, trades: held.current, finished, note }); };
  const drawn = drawings.list.filter((d) => isTrade(d.kind)), drawing = drawn.find((d) => d.id === drawings.picked) ?? drawn[drawn.length - 1] ?? null;

  // ------------------------------------------------------------------ the chart
  const box = useRef<HTMLDivElement>(null), chart = useRef<IChartApi | null>(null), s = useRef<Record<string, ISeriesApi<any>>>({});
  const marks = useRef<ISeriesMarkersPluginApi<Time> | null>(null), lines = useRef<IPriceLine[]>([]);
  const painted = useRef({ minutes: 0, n: 0 });
  const [stage, setStage] = useState<{ chart: IChartApi; series: ISeriesApi<any> } | null>(null);
  const [hover, setHover] = useState<number | null>(null);
  useEffect(() => {
    const c = createChart(box.current!, LOOK);
    const quiet = { lineWidth: 1 as const, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false };
    s.current = {
      candles: c.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, borderVisible: false, wickUpColor: UP, wickDownColor: DOWN, priceFormat: { type: 'price', precision: digits, minMove: 10 ** -digits } }),
      a20: c.addSeries(LineSeries, { ...quiet, color: GOLD }), a50: c.addSeries(LineSeries, { ...quiet, color: '#22d3ee' }), a200: c.addSeries(LineSeries, { ...quiet, lineWidth: 2, color: VIOLET }),
    };
    marks.current = createSeriesMarkers(s.current.candles, []);
    c.subscribeCrosshairMove((e) => setHover(e.time ? (e.time as number) : null));
    chart.current = c;
    painted.current = { minutes: 0, n: 0 };
    setStage({ chart: c, series: s.current.candles });
    return () => { setStage(null); c.remove(); chart.current = null; };
  }, [digits]);

  // With the date hidden the axis only shows weekdays and clock times.
  useEffect(() => {
    const show = (x: Time, o: Intl.DateTimeFormatOptions) => new Date((x as number) * 1000).toLocaleString([], { ...o, timeZone: 'UTC' });       // shift() made it your time already
    const clock = { hour: '2-digit', minute: '2-digit' } as const, day = hide ? { weekday: 'short' } as const : { weekday: 'short', day: 'numeric', month: 'short', year: '2-digit' } as const;
    chart.current?.applyOptions({
      localization: { timeFormatter: (x: Time) => show(x, minutes === 1440 ? day : { ...day, ...clock }) },
      timeScale: { tickMarkFormatter: hide ? (x: Time, kind: TickMarkType) => show(x, kind >= TickMarkType.Time ? clock : { weekday: 'short' }) : undefined },
    });
  }, [hide, minutes, stage]);

  const all = t.candles(minutes), n = all.length, end = all[n - 1];
  const candles = useMemo(() => [...all], [all, n, end]);                   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!chart.current) return;
    const { candles: main, a20, a50, a200 } = s.current, was = painted.current, next = was.minutes === minutes && candles.length >= was.n && candles.length - was.n < 50;
    const bar = (c: Candle) => ({ time: shift(c[0], minutes), open: c[1], high: c[2], low: c[3], close: c[4] });
    if (next) candles.slice(Math.max(0, was.n - 1)).forEach((c) => main.update(bar(c)));
    else main.setData(candles.map(bar));
    painted.current = { minutes, n: candles.length };
    if (was.minutes !== minutes) {
      const small = box.current!.clientWidth < 600;
      chart.current.priceScale('right').applyOptions({ autoScale: true });
      chart.current.timeScale().setVisibleLogicalRange({ from: candles.length - (small ? 50 : 120), to: candles.length + (small ? 12 : 18) });
    }
    const closes = view.averages ? candles.map((c) => c[4]) : [];
    ([[a20, 20], [a50, 50], [a200, 200]] as const).forEach(([line, k]) => line.setData(ema(closes, k).flatMap((v, i) => (v === null ? [] : [{ time: shift(candles[i][0], minutes), value: v }]))));
  }, [candles, minutes, view.averages, stage]);

  // Your trades: an arrow where you got in, a dot where you got out.
  useEffect(() => {
    if (!marks.current || !candles.length) return;
    const times = candles.map((c) => c[0]), list: SeriesMarker<Time>[] = [];
    const add = (at: number, m: Omit<SeriesMarker<Time>, 'time'>) => {
      const day = minutes === 1440 ? at + now[6] * 3600 : at;                  // daily candles carry HFM's date
      let i = times.length - 1;
      while (i >= 0 && times[i] > day) i--;
      if (i >= 0) list.push({ ...m, time: shift(times[i], minutes) } as SeriesMarker<Time>);
    };
    for (const x of trades) {
      if (x.opened === null) continue;
      const buy = x.side === 'BUY';
      add(x.opened, { position: buy ? 'belowBar' : 'aboveBar', shape: buy ? 'arrowUp' : 'arrowDown', color: '#fff', text: buy ? 'Buy' : 'Sell' });
      if (x.status === 'CLOSED') add(x.closed!, { position: buy ? 'aboveBar' : 'belowBar', shape: 'circle', color: x.r! > 0 ? UP : DOWN, text: `${signed(x.r!)}R` });
    }
    marks.current.setMarkers(list.sort((a, b) => (a.time as number) - (b.time as number)));
  }, [trades, candles.length, minutes, stage]);                             // eslint-disable-line react-hooks/exhaustive-deps

  const ranges = view.range ? ([240, 60] as const).filter((m) => m >= minutes || minutes < 240).map((m) => { const c = t.closed(m); return { m, c: c[c.length - 1] }; }).filter((x) => x.c) : [];
  const shown = JSON.stringify([ranges.map((r) => [r.m, r.c[2], r.c[3]]), mine && [mine.status, mine.side, mine.entry ?? mine.level, mine.stop, mine.target]]);
  useEffect(() => {
    const main = s.current.candles;
    if (!main) return;
    lines.current.forEach((l) => main.removePriceLine(l));
    lines.current = [];
    const line = (price: number | null, color: string, title: string, lineStyle = LineStyle.Dashed, lineWidth: 1 | 2 = 1) => { if (price !== null) lines.current.push(main.createPriceLine({ price, color, title, lineStyle, lineWidth, axisLabelVisible: true })); };
    ranges.forEach(({ m, c }) => { const h = m === 240 ? '4h' : '1h', style = m === 240 ? LineStyle.Solid : LineStyle.Dashed; line(c[2], BLUE, `${h} high`, style); line(c[3], BLUE, `${h} low`, style); });
    if (mine) { line(mine.entry ?? mine.level, '#ffffff', mine.status === 'WAITING' ? 'Waiting' : mine.side === 'BUY' ? 'Buy' : 'Sell', LineStyle.Solid, 2); line(mine.stop, DOWN, 'Stop'); line(mine.target, UP, 'Target'); }
  }, [shown, stage]);                                                       // eslint-disable-line react-hooks/exhaustive-deps

  const lastTime = candles.length ? shift(candles[candles.length - 1][0], minutes) : 0;
  const bar = hover === null || hover === lastTime ? end : candles.find((c) => shift(c[0], minutes) === hover) ?? end;
  const showTrade = (x: PracticeTrade) => {
    const from = x.opened ?? x.placed, i = candles.findIndex((c, k) => c[0] <= from && (k === candles.length - 1 || candles[k + 1][0] > from));
    if (i >= 0) { chart.current?.timeScale().setVisibleLogicalRange({ from: i - 50, to: i + 60 }); if (!full) panel.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }); }
  };
  const control = 'h-9 px-3 rounded-lg flex items-center gap-1.5 text-xs font-semibold border border-trade-border text-text-secondary hover:text-text-primary hover:bg-trade-elevated transition-colors whitespace-nowrap';
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <button type="button" onClick={back} className="p-2 rounded-lg text-text-secondary hover:text-text-primary hover:bg-trade-elevated" title="All replays" aria-label="All replays"><ArrowLeft className="w-5 h-5" /></button>
          <div><h1 className="text-2xl sm:text-3xl font-bold text-text-primary">{nice(symbol)} <span className="gradient-text">replay</span></h1>
            <p className="text-sm text-text-secondary">{moment(t.at, hide)}{hide && ', the date is hidden until you finish'}</p></div>
        </div>
        <dl className="flex gap-6 text-right">
          <div><dt className="text-xs text-text-secondary">Practice balance</dt><dd className="font-mono font-bold text-text-primary">{num(balance)}</dd></div>
          <div><dt className="text-xs text-text-secondary">{made.length} {made.length === 1 ? 'trade' : 'trades'}</dt><dd className={`font-mono font-bold ${tone(total)}`}>{signed(total)}R</dd></div>
        </dl>
      </div>
      <div ref={panel as React.RefObject<HTMLDivElement>} className={full ? 'tf-full' : ''}>
        <div className={full ? 'flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_20rem] grid-rows-[minmax(0,1fr)_auto] lg:grid-rows-1 gap-4' : 'grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_21rem] gap-5 items-start'}>
          <section className={full ? 'flex flex-col min-h-0 min-w-0' : 'glass p-3 sm:p-5 min-w-0'}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2"><div className="flex gap-1">{frames.map(([m, name]) => <Pill key={m} on={m === minutes} onClick={() => setView({ ...view, minutes: m })}>{name}</Pill>)}</div>
                {LAYERS.map((l) => (
                  <label key={l.key} title={l.about} className={`flex items-center gap-2 text-xs cursor-pointer transition-colors ${view[l.key] ? 'text-text-primary' : 'text-text-secondary'}`}>
                    <input type="checkbox" className="sr-only peer" checked={view[l.key]} onChange={(e) => setView({ ...view, [l.key]: e.target.checked })} />
                    <span className="w-3.5 h-3.5 rounded border-2 peer-focus-visible:ring-2 ring-trade-blue" style={{ borderColor: l.color, background: view[l.key] ? l.color : 'transparent' }} />{l.name}</label>))}</div>
              <button type="button" onClick={toggleFull} aria-pressed={full} title={full ? 'Close full screen (Esc)' : 'Full screen'} aria-label={full ? 'Close full screen' : 'Full screen'} className="px-2 h-8 rounded-lg flex items-center gap-1.5 text-xs font-semibold text-text-secondary hover:text-text-primary hover:bg-trade-elevated transition-colors">
                {full ? <><Minimize2 className="w-4 h-4" />Close</> : <Maximize2 className="w-4 h-4" />}</button>
            </div>
            <DrawingBar store={drawings} ready />
            {end && <div className="mt-1 mb-2 text-xs text-text-secondary flex flex-wrap gap-x-4 font-mono"><span>O {quote(symbol, bar[1])}</span><span>H {quote(symbol, bar[2])}</span><span>L {quote(symbol, bar[3])}</span><span className="text-text-primary">C {quote(symbol, bar[4])}</span></div>}
            <div className={full ? 'relative flex-1 min-h-0' : 'relative'}>
              <div ref={box} className={full ? 'absolute inset-0' : 'w-full h-[400px] sm:h-[560px]'} role="img" aria-label={`${nice(symbol)} candles`} />
              {stage && <DrawingLayer store={drawings} chart={stage.chart} series={stage.series} candles={candles} minutes={minutes} hideDate={hide} />}
            </div>
            {finished ? <p className="mt-3 pt-3 border-t border-trade-border text-sm text-text-secondary">Finished. It ran from {moment(replay.start, false)} to {moment(t.at, false)}.</p> : (
              <div className="flex flex-wrap items-center gap-2 mt-3 pt-3 border-t border-trade-border" role="toolbar" aria-label="Replay">
                <button type="button" onClick={() => setPlaying(!playing)} title="Space" className="btn-primary !py-0 h-9 !px-4">{playing ? <><Pause className="w-4 h-4" />Pause</> : <><Play className="w-4 h-4" />Play</>}</button>
                <button type="button" onClick={() => { setPlaying(false); go(whole ? 'candle' : 'step', minutes); }} title="Right arrow" className={control}><SkipForward className="w-4 h-4" />{whole ? 'Next candle' : `Next ${base} minutes`}</button>
                <button type="button" disabled={busy} onClick={() => { setPlaying(false); go('setup', minutes); }} title="Runs on until a 4h Candle Range setup is complete, or something happens to your trade" className={control}><FastForward className="w-4 h-4" />Next 4h setup</button>
                <span className="flex items-center gap-1" role="group" aria-label="Speed">{SPEEDS.map((x) => <Pill key={x} on={x === speed} onClick={() => setView({ ...view, speed: x })} title={`${x} a second`}>{x}x</Pill>)}</span>
                {minutes > base && <label className="flex items-center gap-1.5 text-xs text-text-secondary cursor-pointer"><input type="checkbox" checked={!whole} onChange={(e) => setView({ ...view, whole: !e.target.checked })} />Watch candles form</label>}
                <button type="button" onClick={finish} onBlur={() => setSure(false)} className={`${control} ml-auto`}><Flag className="w-4 h-4" />{sure && mine ? (mine.status === 'OPEN' ? 'Close the trade and finish?' : 'Cancel the order and finish?') : 'Finish'}</button>
              </div>)}
          </section>
          <div className={full ? 'space-y-4 min-w-0 overflow-y-auto max-h-[45vh] lg:max-h-none' : 'space-y-5 min-w-0'}>
            {!finished && <Ticket symbol={symbol} digits={digits} now={now} slip={slip} risk={mine?.risk ?? risk} trade={mine} setup={setup} drawing={drawing} onPlace={order} onChange={change}
              onHalf={() => mine && change(closeHalf(mine, now, slip))} onClose={() => mine && close(mine)} onCancel={() => mine && change({ ...mine, status: 'CANCELLED', closed: now[0] })} />}
            {!finished && setup && (
              <Card title={`4h ${setup.side.toLowerCase()} setup`} icon={Target}>
                <p className="text-sm text-text-secondary">The last 4h candle went {setup.side === 'SELL' ? `above ${quote(symbol, setup.high)}` : `below ${quote(symbol, setup.low)}`} and closed back inside the range.</p>
                <p className="text-xs font-mono text-text-secondary mt-2">Stop {quote(symbol, setup.stop)}<br />Middle {quote(symbol, setup.mid)}<br />Target {quote(symbol, setup.target)}</p>
                <p className="text-xs text-text-secondary mt-2">The bare rules had no edge in testing. Which ones you skip is what you practise here.</p>
              </Card>)}
            {full && <p className="text-xs text-text-secondary">{moment(t.at, hide)}. Balance <span className="font-mono text-text-primary">{num(balance)}</span>, <span className={`font-mono ${tone(total)}`}>{signed(total)}R</span>{made.length > 0 && <>, last trade <span className={`font-mono ${tone(made[made.length - 1].r)}`}>{signed(made[made.length - 1].r!)}R</span></>}</p>}
          </div>
        </div>
      </div>
      <Card title="Trades in this replay" icon={ListChecks}>
        <TradeList symbol={symbol} trades={trades} hide={hide} onChange={change} onShow={showTrade} />
        <label className="block text-xs text-text-secondary mt-4">Notes
          <textarea className="input mt-1 min-h-[5rem]" maxLength={4000} value={note} placeholder="What did you learn?" onChange={(e) => { setNote(e.target.value); keep({ note: e.target.value }); }} /></label>
      </Card>
    </div>
  );
};

export default Session;
