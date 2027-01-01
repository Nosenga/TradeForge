import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDownRight, ArrowUpRight, Eye, EyeOff, Magnet, Minus, MousePointer2, MoveRight, Rows2, Ruler, SeparatorVertical, StickyNote, RectangleHorizontal, Slash, Tally4, Trash2, TrendingUp, Undo2 } from 'lucide-react';
import type { IChartApi, ISeriesApi, ISeriesPrimitive, Logical, Time } from 'lightweight-charts';
import { quote } from '../desk/shared';
import { FIB, isTrade, load, moved, reward, save, span, toIndex, toTime, type Drawing, type Kind, type Point } from './drawing';

type Candle = [number, number, number, number, number];
const UP = '#00e676', DOWN = '#ff3d57';
const COLORS = ['#60a5fa', '#e879f9', '#fbbf24', '#00e676', '#ff3d57', '#ffffff'];
const COLOR: Record<Kind, string> = { trend: COLORS[0], path: COLORS[2], channel: COLORS[0], ray: COLORS[1], vertical: '#94a3b8', ruler: '#22d3ee', note: COLORS[2], level: COLORS[1], zone: COLORS[0], fib: '#fb923c', buy: UP, sell: DOWN };
const TOOLS: { kind: Kind; name: string; icon: React.ElementType; how: string }[] = [
  { kind: 'trend', name: 'Trend line', icon: Slash, how: 'Click where the line starts, then where it ends.' },
  { kind: 'path', name: 'Path', icon: TrendingUp, how: 'Click point after point. Click the last point again to finish.' },
  { kind: 'channel', name: 'Parallel channel', icon: Rows2, how: 'Click where the line starts and ends, then how wide the channel is.' },
  { kind: 'level', name: 'Horizontal line', icon: Minus, how: 'Click the price for the line.' },
  { kind: 'ray', name: 'Horizontal ray', icon: MoveRight, how: 'Click where the line starts. It runs on to the right.' },
  { kind: 'vertical', name: 'Vertical line', icon: SeparatorVertical, how: 'Click the moment for the line.' },
  { kind: 'zone', name: 'Rectangle', icon: RectangleHorizontal, how: 'Click one corner, then the opposite one.' },
  { kind: 'fib', name: 'Fibonacci', icon: Tally4, how: 'Click where the move started, then where it ended.' },
  { kind: 'ruler', name: 'Ruler', icon: Ruler, how: 'Click two points to measure the distance, percent, candles and time.' },
  { kind: 'note', name: 'Text note', icon: StickyNote, how: 'Click where the note goes, then type it.' },
  { kind: 'buy', name: 'Buy position', icon: ArrowUpRight, how: 'Click your entry price. Then drag the stop and the target.' },
  { kind: 'sell', name: 'Sell position', icon: ArrowDownRight, how: 'Click your entry price. Then drag the stop and the target.' },
];
const NAME = Object.fromEntries(TOOLS.map((x) => [x.kind, x.name])) as Record<Kind, string>;

/** State of the drawings of one market. Every change is kept in this browser and can be undone.
 *  `place` is where they are kept: the Replay page keeps its own, so a live drawing can't give the future away. */
export const useDrawings = (symbol: string, place = symbol) => {
  const [state, setState] = useState(() => ({ place, list: load(place) }));
  const [tool, setTool] = useState<Kind | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [visible, setVisible] = useState(true);
  const [snap, setSnap] = useState(() => localStorage.getItem('tf-snap') !== 'off');
  const past = useRef<Drawing[][]>([]);
  const [undos, setUndos] = useState(0);
  if (state.place !== place) setState({ place, list: load(place) });                  // another market: its own drawings
  useEffect(() => { past.current = []; setUndos(0); setPicked(null); setTool(null); }, [place]);
  useEffect(() => { localStorage.setItem('tf-snap', snap ? 'on' : 'off'); }, [snap]);
  const list = state.place === place ? state.list : [];
  const put = useCallback((next: Drawing[], before?: Drawing[]) => {
    if (before) { past.current = [...past.current.slice(-49), before]; setUndos(past.current.length); }
    save(place, next);
    setState({ place, list: next });
  }, [place]);
  const undo = useCallback(() => {
    const before = past.current.pop();
    setUndos(past.current.length);
    if (before) { put(before); setPicked(null); }
  }, [put]);
  const remove = useCallback((id: string) => { put(list.filter((d) => d.id !== id), list); setPicked(null); }, [list, put]);
  const choose = (kind: Kind | null) => { setTool(kind); setPicked(null); if (kind) setVisible(true); };
  return { symbol, list, put, undo, undos, remove, tool, choose, picked, setPicked, visible, setVisible, snap, setSnap };
};
type Store = ReturnType<typeof useDrawings>;

export const DrawingBar: React.FC<{ store: Store; ready: boolean }> = ({ store, ready }) => {
  const { tool, choose, list, visible, picked } = store;
  const chosen = list.find((d) => d.id === picked);
  const button = (on: boolean) => `h-8 min-w-[2rem] px-2 rounded-lg flex items-center justify-center gap-1.5 text-xs font-semibold transition-colors disabled:opacity-40 ${on ? 'bg-trade-blue/20 text-text-primary' : 'text-text-secondary hover:text-text-primary hover:bg-trade-elevated'}`;
  const change = (what: Partial<Drawing>) => chosen && store.put(list.map((d) => (d.id === chosen.id ? { ...d, ...what } : d)), list);
  const middle = (on: boolean) => { change({ middle: on }); localStorage.setItem('tf-middle', on ? 'on' : 'off'); };      // new rectangles start the same way
  return (
    <div className="mt-3 pt-3 border-t border-trade-border">
      <div className="flex flex-wrap items-center gap-1" role="toolbar" aria-label="Drawing tools">
        <button type="button" title="Move the chart, pick a drawing" aria-label="Pointer" aria-pressed={!tool} disabled={!ready} className={button(!tool)} onClick={() => choose(null)}><MousePointer2 className="w-4 h-4" /></button>
        {TOOLS.map(({ kind, name, icon: Icon }) => (
          <button key={kind} type="button" title={name} aria-label={name} aria-pressed={tool === kind} disabled={!ready} className={button(tool === kind)} onClick={() => choose(tool === kind ? null : kind)}>
            <Icon className={`w-4 h-4 ${kind === 'buy' ? 'text-trade-green' : kind === 'sell' ? 'text-trade-red' : ''}`} />{isTrade(kind) && <span>{kind === 'buy' ? 'Buy' : 'Sell'}</span>}</button>
        ))}
        <span className="w-px h-5 bg-trade-border mx-1" />
        <button type="button" title="Snap to the open, high, low or close of a candle" aria-label="Snap to candles" aria-pressed={store.snap} className={button(store.snap)} onClick={() => store.setSnap(!store.snap)}><Magnet className="w-4 h-4" /></button>
        <button type="button" title="Undo" aria-label="Undo" disabled={!store.undos} className={button(false)} onClick={store.undo}><Undo2 className="w-4 h-4" /></button>
        <button type="button" title={visible ? 'Hide drawings' : 'Show drawings'} aria-label={visible ? 'Hide drawings' : 'Show drawings'} disabled={!list.length} className={button(false)} onClick={() => { store.setVisible(!visible); store.setPicked(null); }}>
          {visible ? <Eye className="w-4 h-4" /> : <EyeOff className="w-4 h-4 text-trade-yellow" />}</button>
        <button type="button" title="Delete every drawing on this market" aria-label="Delete all drawings" disabled={!list.length} className={button(false)} onClick={() => { store.put([], list); store.setPicked(null); }}><Trash2 className="w-4 h-4" /><span>All</span></button>
      </div>
      <div className="min-h-[1.75rem] mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-secondary">
        {tool ? <><span className="text-text-primary">{TOOLS.find((x) => x.kind === tool)!.how}{tool !== 'path' && ' Esc stops.'}</span>{tool === 'path' && <button type="button" className="text-trade-blue font-semibold p-1" onClick={() => choose(null)}>Done</button>}</>
          : chosen ? (<>
            <span className="text-text-primary">{NAME[chosen.kind]}</span>
            {!isTrade(chosen.kind) && <span className="flex gap-1.5">{COLORS.map((c, i) => <button key={c} type="button" aria-label={`Colour ${i + 1}`} onClick={() => change({ color: c })} className="w-4 h-4 rounded-full border-2" style={{ background: c, borderColor: (chosen.color ?? COLOR[chosen.kind]) === c ? '#fff' : 'transparent', boxShadow: '0 0 0 1px #1f1f2e' }} />)}</span>}
            {chosen.kind === 'note' && <input key={chosen.id} autoFocus maxLength={120} placeholder="Type your note" aria-label="Note" value={chosen.text ?? ''} className="input !w-64 !py-1 !text-xs"
              onChange={(e) => store.put(list.map((d) => (d.id === chosen.id ? { ...d, text: e.target.value } : d)))} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === 'Escape') store.setPicked(null); }} />}
            {(chosen.kind === 'zone' || chosen.kind === 'channel') && <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" checked={!!chosen.middle} onChange={(e) => middle(e.target.checked)} />Middle line</label>}
            {isTrade(chosen.kind) && <span className="font-mono">Entry {quote(store.symbol, chosen.a.p)} · Stop {quote(store.symbol, chosen.stop!)} · Target {quote(store.symbol, chosen.target!)} · {reward(chosen)?.toFixed(1)}R</span>}
            <button type="button" className="flex items-center gap-1 text-trade-red font-semibold" onClick={() => store.remove(chosen.id)}><Trash2 className="w-3.5 h-3.5" />Delete</button>
          </>) : <span>{!visible && list.length ? 'Your drawings are hidden.' : list.length ? 'Click a drawing to move, colour or delete it.' : 'Pick a tool to draw. Drawings are saved and show on every timeframe.'}</span>}
      </div>
    </div>
  );
};

interface Drag { id: string; part: string; from: Point; at: number; start: Drawing; before: Drawing[]; changed: boolean }

/** The layer on top of the candles. It follows the chart and only catches the mouse on a drawing, or while a tool is on. */
export const DrawingLayer: React.FC<{ store: Store; chart: IChartApi; series: ISeriesApi<any>; candles: Candle[]; minutes: number; hideDate?: boolean }> = ({ store, chart, series, candles, minutes, hideDate }) => {
  const { list, put, tool, choose, picked, setPicked, visible, snap, symbol, remove, undo } = store;
  const svg = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0, seen: '' });
  const [draft, setDraft] = useState<Drawing | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const pressed = useRef<{ x: number; y: number } | null>(null);
  const last = useRef<{ x: number; y: number } | null>(null);                             // where a path's newest point was clicked
  const step = minutes * 60;
  const times = useMemo(() => candles.map((c) => c[0]), [candles]);

  // The library paints when anything moves (scroll, zoom, a new price). Each paint tells this layer to look again.
  useEffect(() => {
    let id = 0, gone = false;
    const look = () => {
      id = 0;
      if (gone) return;
      const scale = chart.timeScale(), w = scale.width(), h = chart.panes()[0]?.getHeight() ?? 0;
      const seen = [scale.logicalToCoordinate(0 as Logical), scale.logicalToCoordinate(100 as Logical), series.coordinateToPrice(0), series.coordinateToPrice(h)].join();
      setSize((s) => (s.w === w && s.h === h && s.seen === seen ? s : { w, h, seen }));
    };
    const ask = () => { if (!id) id = requestAnimationFrame(look); };
    const views = [{ renderer: () => ({ draw: ask }) }];
    const watcher: ISeriesPrimitive<Time> = { paneViews: () => views };
    series.attachPrimitive(watcher);
    ask();
    return () => { gone = true; cancelAnimationFrame(id); try { series.detachPrimitive(watcher); } catch { /* the chart is gone already */ } };
  }, [chart, series]);

  // The library only knows whole candles. A point from another timeframe can lie in between two.
  const X = (t: number) => {
    const i = toIndex(times, step, t), k = Math.floor(i), scale = chart.timeScale();
    const a = (scale.logicalToCoordinate(k as Logical) as number | null) ?? -9999, b = (scale.logicalToCoordinate((k + 1) as Logical) as number | null) ?? a;
    return a + (i - k) * (b - a);
  };
  const Y = (p: number) => (series.priceToCoordinate(p) as number | null) ?? -9999;
  const index = (x: number) => (chart.timeScale().coordinateToLogical(x) as number | null) ?? 0;
  const place = (e: { clientX: number; clientY: number }) => { const r = svg.current!.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  const point = (x: number, y: number): Point => {
    const i = Math.round(index(x)), c = candles[i];
    let p = series.coordinateToPrice(y) as number | null;
    if (snap && c) { const near = [c[1], c[2], c[3], c[4]].map((v) => [Math.abs(Y(v) - y), v]).sort((a, b) => a[0] - b[0])[0]; if (near[0] <= 8) p = near[1]; }
    return { t: toTime(times, step, i), p: p ?? 0 };
  };

  /** How far a channel's second line lies from its first when it goes through this spot. */
  const gap = (d: Drawing, x: number, y: number) => {
    const x1 = X(d.a.t), x2 = X(d.b.t), along = x1 === x2 ? 0 : (x - x1) / (x2 - x1);
    return (series.coordinateToPrice(y) as number) - (d.a.p + along * (d.b.p - d.a.p));
  };
  const second = (d: Drawing, x: number, y: number) => {                // a channel asks for a third click
    if (d.kind !== 'channel') finish({ ...d, b: point(x, y) });
    else if (d.gap === undefined) setDraft({ ...d, b: point(x, y), gap: 0 });
    else finish({ ...d, gap: gap(d, x, y) });
  };
  const finish = (d: Drawing) => { put([...list, d], list); setDraft(null); choose(null); setPicked(d.id); };
  const down = (e: React.PointerEvent) => {
    if (!tool || e.button) return;
    e.preventDefault();
    const { x, y } = place(e), at = point(x, y), id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
    if (tool === 'path') {
      const again = last.current && Math.hypot(x - last.current.x, y - last.current.y) <= 8;
      if (draft && again) { if (draft.via?.length) choose(null); return; }                            // the last point once more: done
      last.current = { x, y };
      setDraft(draft ? { ...draft, via: [...draft.via!, at], b: at } : { id, kind: tool, a: at, b: at, via: [] });
      return;
    }
    if (draft) { second(draft, x, y); return; }
    if (tool === 'level' || tool === 'ray' || tool === 'vertical' || tool === 'note') { finish({ id, kind: tool, a: at, b: at }); return; }
    if (isTrade(tool)) {                                              // a stop an eighth of the screen away and a target at 2R, ready to drag
      const side = tool === 'buy' ? 1 : -1, risk = Math.abs((series.coordinateToPrice(0) as number) - (series.coordinateToPrice(size.h) as number)) / 8;
      const end = toTime(times, step, Math.round(index(x)) + Math.max(8, Math.round((index(size.w) - index(0)) / 6)));
      finish({ id, kind: tool, a: at, b: { t: end, p: at.p }, stop: at.p - side * risk, target: at.p + side * risk * 2 });
      return;
    }
    pressed.current = { x, y };
    svg.current!.setPointerCapture(e.pointerId);
    setDraft({ id, kind: tool, a: at, b: at, ...((tool === 'zone' || tool === 'channel') && localStorage.getItem('tf-middle') === 'on' ? { middle: true } : {}) });
  };
  const move = (e: React.PointerEvent) => {
    const { x, y } = place(e);
    if (draft) { setDraft(draft.gap === undefined ? { ...draft, b: point(x, y) } : { ...draft, gap: gap(draft, x, y) }); return; }
    if (!drag) return;
    const to = point(x, y), by = Math.round(index(x)) - drag.at;
    const p = (series.coordinateToPrice(y) as number) - drag.from.p;
    const next = drag.part === 'gap' ? { ...drag.start, gap: gap(drag.start, x, y) } : moved(drag.start, drag.part, to, { p, shift: (t) => toTime(times, step, toIndex(times, step, t) + by) });
    if (!drag.changed) setDrag({ ...drag, changed: true });
    put(list.map((d) => (d.id === drag.id ? next : d)), drag.changed ? undefined : drag.before);
  };
  const up = (e: React.PointerEvent) => {
    if (draft && pressed.current) {
      const { x, y } = place(e), far = Math.hypot(x - pressed.current.x, y - pressed.current.y);
      pressed.current = null;
      if (far > 8) second(draft, x, y);              // drawn in one drag; a short press waits for the second click
    }
    setDrag(null);
  };
  const grab = (d: Drawing, part: string) => (e: React.PointerEvent) => {
    if (tool || e.button) return;
    e.preventDefault(); e.stopPropagation();
    const { x, y } = place(e);
    svg.current!.setPointerCapture(e.pointerId);
    setPicked(d.id);
    setDrag({ id: d.id, part, from: { t: 0, p: series.coordinateToPrice(y) as number }, at: Math.round(index(x)), start: d, before: list, changed: false });
  };

  // Esc, Done, another tool or the last point again all end a path. What was clicked so far stays, the piece that follows the mouse doesn't.
  useEffect(() => {
    if (draft && draft.kind !== tool && draft.via?.length) { const d = { ...draft, via: draft.via.slice(0, -1), b: draft.via[draft.via.length - 1] }; put([...list, d], list); if (!tool) setPicked(d.id); }
    if (draft?.kind !== tool) setDraft(null);
    pressed.current = null; last.current = null;
  }, [tool]);                                                                // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setDraft(null); }, [symbol]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest?.('input:not([type=checkbox]), select, textarea')) return;
      if (e.key === 'Escape' || (e.key === 'Enter' && tool === 'path')) { e.preventDefault(); choose(null); }
      else if ((e.key === 'Delete' || e.key === 'Backspace') && picked) { e.preventDefault(); remove(picked); }
      else if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z') { e.preventDefault(); undo(); }
    };
    // A click beside every drawing lets go of the one you picked.
    const away = (e: PointerEvent) => { const at = e.target as HTMLElement; if (picked && at.closest?.('.tv-lightweight-charts')) setPicked(null); };
    window.addEventListener('keydown', key);
    window.addEventListener('pointerdown', away);
    return () => { window.removeEventListener('keydown', key); window.removeEventListener('pointerdown', away); };
  });
  // The wheel over a drawing still zooms the chart.
  const wheel = (e: React.WheelEvent) => {
    const canvas = svg.current?.parentElement?.querySelector('.tv-lightweight-charts td:nth-child(2) canvas');
    canvas?.dispatchEvent(new WheelEvent('wheel', { deltaX: e.deltaX, deltaY: e.deltaY, deltaMode: e.deltaMode, clientX: e.clientX, clientY: e.clientY, bubbles: true, cancelable: true }));
  };

  if (!size.w || !times.length) return <svg ref={svg} className="absolute inset-0 pointer-events-none" width={0} height={0} />;
  const { w, h } = size;
  const text = (x: number, y: number, s: string, fill: string, end = false) => <text x={x} y={y} fill={fill} fontSize="11" fontFamily="'JetBrains Mono', monospace" textAnchor={end ? 'end' : 'start'} style={{ paintOrder: 'stroke', stroke: '#0b0b0c', strokeWidth: 3 }}>{s}</text>;
  const shape = (d: Drawing) => {
    const c = d.color ?? COLOR[d.kind], on = d.id === picked, live = d !== draft && !tool;
    const x1 = X(d.a.t), x2 = X(d.b.t), y1 = Y(d.a.p), y2 = Y(d.b.p), left = Math.min(x1, x2), right = Math.max(x1, x2);
    const hold = { onPointerDown: grab(d, 'all'), style: { pointerEvents: live ? ('auto' as const) : ('none' as const), cursor: 'move', touchAction: 'none' as const } };
    const line = (xa: number, ya: number, xb: number, yb: number, key?: React.Key, dash?: string, grip = xb) => (
      <g key={key}><line x1={xa} y1={ya} x2={xb} y2={yb} stroke={c} strokeWidth={on ? 2.5 : 1.75} strokeDasharray={dash} /><line x1={xa} y1={ya} x2={grip} y2={yb} stroke="transparent" strokeWidth={14} {...hold} /></g>);
    const dot = (part: string, x: number, y: number, cursor = 'grab') => (
      <g key={part}><circle cx={x} cy={y} r={5} fill="#0b0b0c" stroke={c} strokeWidth={2} /><circle cx={x} cy={y} r={14} fill="transparent" onPointerDown={grab(d, part)} style={{ pointerEvents: live ? 'auto' : 'none', cursor, touchAction: 'none' }} /></g>);
    if (d.kind === 'level') return <g key={d.id}>{line(0, y1, w, y1)}{text(w - 6, y1 - 6, quote(symbol, d.a.p), c, true)}{on && dot('a', w / 2, y1, 'ns-resize')}</g>;
    if (d.kind === 'trend') return <g key={d.id}>{line(x1, y1, x2, y2)}{on && <>{dot('a', x1, y1)}{dot('b', x2, y2)}</>}</g>;
    if (d.kind === 'ray') return <g key={d.id}>{line(x1, y1, Math.max(w, x1), y1)}{text(w - 6, y1 - 6, quote(symbol, d.a.p), c, true)}{on && dot('a', x1, y1)}</g>;
    if (d.kind === 'vertical') return <g key={d.id}>{line(x1, 0, x1, h, 'v', '6 4')}{text(x1 + 6, h - 8, new Date(d.a.t * 1000).toLocaleString([], { ...(hideDate ? { weekday: 'short' } : { day: 'numeric', month: 'short' }), hour: '2-digit', minute: '2-digit' }), c)}{on && dot('a', x1, h / 2, 'ew-resize')}</g>;
    if (d.kind === 'note') {
      const words = d.text || 'Note', wide = words.length * 7.3 + 16;
      return <g key={d.id}><rect x={x1} y={y1 - 13} width={wide} height={26} rx={6} fill="#14141c" stroke={c} strokeWidth={on ? 2 : 1} {...hold} /><text x={x1 + 8} y={y1 + 4} fill={c} fontSize="12" fontFamily="'JetBrains Mono', monospace" pointerEvents="none">{words}</text></g>;
    }
    if (d.kind === 'channel') {
      const g = d.gap ?? 0, ya = Y(d.a.p + g), yb = Y(d.b.p + g), my = [Y(d.a.p + g / 2), Y(d.b.p + g / 2)];
      return <g key={d.id}><polygon points={`${x1},${y1} ${x2},${y2} ${x2},${yb} ${x1},${ya}`} fill={c} fillOpacity={0.1} {...hold} />{line(x1, y1, x2, y2, 1)}{line(x1, ya, x2, yb, 2)}
        {d.middle && <line x1={x1} y1={my[0]} x2={x2} y2={my[1]} stroke={c} strokeWidth={1.5} strokeDasharray="5 4" pointerEvents="none" />}
        {on && <>{dot('a', x1, y1)}{dot('b', x2, y2)}{dot('gap', (x1 + x2) / 2, (ya + yb) / 2, 'ns-resize')}</>}</g>;
    }
    if (d.kind === 'ruler') {
      const by = d.b.p - d.a.p, tone = by >= 0 ? UP : DOWN, bars = Math.round(toIndex(times, step, d.b.t) - toIndex(times, step, d.a.t)), sign = by >= 0 ? '+' : '-', mx = (x1 + x2) / 2, my = (y1 + y2) / 2, edge = Math.min(Math.max(mx, 85), w - 85), low = by >= 0 ? Math.max(30, y2 - 22) : Math.min(h - 24, y2 + 18);
      return <g key={d.id}><rect x={left} y={Math.min(y1, y2)} width={right - left} height={Math.abs(y2 - y1)} fill={tone} fillOpacity={0.12} stroke={tone} strokeOpacity={on ? 0.9 : 0.4} {...hold} />
        {line(mx, y1, mx, y2, 1)}{line(x1, my, x2, my, 2)}
        <g textAnchor="middle" fontSize="11" fontFamily="'JetBrains Mono', monospace" pointerEvents="none" style={{ paintOrder: 'stroke', stroke: '#0b0b0c', strokeWidth: 3 }}>
          <text x={edge} y={low} fill={tone}>{sign}{quote(symbol, Math.abs(by))} ({sign}{Math.abs(by / d.a.p * 100).toFixed(2)}%)</text><text x={edge} y={low + 14} fill="#e5e7eb">{Math.abs(bars)} candles, {span(d.b.t - d.a.t)}</text></g>
        {on && <>{dot('a', x1, y1)}{dot('b', x2, y2)}</>}</g>;
    }
    if (d.kind === 'path') {
      const at = [d.a, ...(d.via ?? []), d.b].map((q) => [X(q.t), Y(q.p)]), [ex, ey] = at[at.length - 1];
      const from = [...at].reverse().find(([x, y]) => Math.hypot(ex - x, ey - y) > 1), turn = from ? Math.atan2(ey - from[1], ex - from[0]) * 180 / Math.PI : 0;
      return <g key={d.id}>{at.slice(1).map(([x, y], i) => line(at[i][0], at[i][1], x, y, i))}
        {from && <path d="M2 0L-11 -6.5L-11 6.5Z" fill={c} transform={`translate(${ex} ${ey}) rotate(${turn})`} />}
        {on && at.map(([x, y], i) => dot(i === 0 ? 'a' : i === at.length - 1 ? 'b' : `via${i - 1}`, x, y))}</g>;
    }
    if (d.kind === 'zone') return (
      <g key={d.id}><rect x={left} y={Math.min(y1, y2)} width={right - left} height={Math.abs(y2 - y1)} fill={c} fillOpacity={0.14} stroke={c} strokeWidth={on ? 2 : 1} {...hold} />
        {d.middle && <><line x1={left} x2={right} y1={Y((d.a.p + d.b.p) / 2)} y2={Y((d.a.p + d.b.p) / 2)} stroke={c} strokeWidth={1.5} strokeDasharray="5 4" pointerEvents="none" />{right - left > 70 && text(left + 5, Y((d.a.p + d.b.p) / 2) - 4, quote(symbol, (d.a.p + d.b.p) / 2), c)}</>}
        {on && <>{dot('a', x1, y1)}{dot('b', x2, y2)}</>}</g>);
    if (d.kind === 'fib') return (
      <g key={d.id}><line x1={x1} y1={y1} x2={x2} y2={y2} stroke={c} strokeOpacity={0.5} strokeDasharray="4 4" />
        {FIB.map((f) => { const p = d.b.p + (d.a.p - d.b.p) * f; return <g key={f}>{line(left, Y(p), Math.max(right, w), Y(p), f, f === 0.5 || f === 0 || f === 1 ? undefined : '2 3', right)}{text(left + 4, Y(p) - 4, `${(f * 100).toFixed(1).replace('.0', '')}%  ${quote(symbol, p)}`, c)}</g>; })}
        {on && <>{dot('a', x1, y1)}{dot('b', x2, y2)}</>}</g>);
    const ys = Y(d.stop!), yt = Y(d.target!), r = reward(d), wide = Math.max(2, x2 - x1);
    const pct = (p: number) => `${(Math.abs(p - d.a.p) / d.a.p * 100).toFixed(2)}%`;
    return (
      <g key={d.id}>
        <rect x={x1} y={Math.min(y1, yt)} width={wide} height={Math.abs(yt - y1)} fill={UP} fillOpacity={0.15} stroke={UP} strokeOpacity={on ? 0.9 : 0.4} {...hold} />
        <rect x={x1} y={Math.min(y1, ys)} width={wide} height={Math.abs(ys - y1)} fill={DOWN} fillOpacity={0.15} stroke={DOWN} strokeOpacity={on ? 0.9 : 0.4} {...hold} />
        <line x1={x1} y1={y1} x2={x1 + wide} y2={y1} stroke="#fff" strokeWidth={1.5} />
        {text(x1 + 6, yt + (yt < y1 ? -6 : 14), `Target ${quote(symbol, d.target!)}  ${pct(d.target!)}`, UP)}
        {text(x1 + 6, y1 - 5, `${d.kind === 'buy' ? 'Buy' : 'Sell'} ${quote(symbol, d.a.p)}  ${r === null ? '' : `${r.toFixed(1)}R`}`, '#fff')}
        {text(x1 + 6, ys + (ys < y1 ? -6 : 14), `Stop ${quote(symbol, d.stop!)}  ${pct(d.stop!)}`, DOWN)}
        {on && <>{dot('a', x1, y1)}{dot('target', x1 + wide / 2, yt, 'ns-resize')}{dot('stop', x1 + wide / 2, ys, 'ns-resize')}{dot('b', x1 + wide, y1, 'ew-resize')}</>}
      </g>);
  };
  return (
    <svg ref={svg} width={w} height={h} aria-label="Your drawings" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onWheel={wheel}
      className="absolute left-0 top-0 z-[5] overflow-hidden" style={{ pointerEvents: tool ? 'auto' : 'none', cursor: tool ? 'crosshair' : undefined, touchAction: tool ? 'none' : undefined }}>
      {tool && <rect width={w} height={h} fill="transparent" />}
      {visible && list.map(shape)}
      {draft && shape(draft)}
    </svg>
  );
};
