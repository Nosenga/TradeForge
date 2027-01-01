import React, { useEffect, useState } from 'react';
import { Crosshair, PencilRuler, Target } from 'lucide-react';
import type { Drawing } from '../chart/drawing';
import { Card, nice, num, quote, signed, tone } from '../desk/shared';
import { kindOf, marketEntry, openR, wrong, type PracticeTrade, type RangeSetup, type Side, type Step } from './engine';

const read = (s: string) => { const n = Number(s.replace(/[\s,]/g, '')); return s.trim() && Number.isFinite(n) && n > 0 ? n : null; };
const Field: React.FC<{ label: string; value: string; onChange: (s: string) => void; placeholder?: string }> = ({ label, value, onChange, placeholder }) => (
  <label className="block text-xs text-text-secondary">{label}
    <input inputMode="decimal" className="input !py-2 !px-2 mt-1 w-full font-mono !text-[.8rem]" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} /></label>
);

export interface Order { side: Side; level: number | null; stop: number; target: number | null; setup: string | null }
interface Props {
  symbol: string; digits: number; now: Step; slip: number; risk: number; trade: PracticeTrade | null; setup: RangeSetup | null; drawing: Drawing | null;
  onPlace: (o: Order) => void; onChange: (t: PracticeTrade) => void; onHalf: () => void; onClose: () => void; onCancel: () => void;
}

/** Place a practice trade, or look after the one that is running. One at a time. */
const Ticket: React.FC<Props> = (p) => (p.trade ? <Running {...p} trade={p.trade} /> : <New {...p} />);

const New: React.FC<Props> = ({ symbol, digits, now, slip, risk, setup, drawing, onPlace }) => {
  const [side, setSide] = useState<Side>('BUY');
  const [entry, setEntry] = useState(''), [stop, setStop] = useState(''), [target, setTarget] = useState('');
  const [name, setName] = useState<string | null>(null);
  const text = (n: number) => n.toFixed(digits);
  const level = read(entry), sl = read(stop), tp = read(target);
  const from = level ?? marketEntry(side, now, slip), d = side === 'BUY' ? 1 : -1;
  const typo = (entry.trim() && level === null) || (stop.trim() && sl === null) || (target.trim() && tp === null);
  const bad = typo ? 'One of the prices isn\'t a number.' : wrong(side, from, sl, tp), distance = sl !== null && !bad ? Math.abs(from - sl) : null;
  const cost = distance ? (now[5] + 2 * slip) / distance * 100 : null;
  const fill = (s: Side, e: number | null, a: number, b: number | null, what: string | null) => { setSide(s); setEntry(e === null ? '' : text(e)); setStop(text(a)); setTarget(b === null ? '' : text(b)); setName(what); };
  return (
    <Card title="Practice trade" icon={Crosshair} right={<span className="text-xs text-text-secondary font-mono">risk {num(risk)}</span>}>
      <div className="grid grid-cols-2 gap-2" role="group" aria-label="Side">
        {(['BUY', 'SELL'] as const).map((x) => (
          <button key={x} type="button" aria-pressed={side === x} onClick={() => { setSide(x); setName(null); }}
            className={`py-2 rounded-lg text-sm font-bold border transition-colors ${side !== x ? 'border-trade-border text-text-secondary hover:text-text-primary' : x === 'BUY' ? 'border-trade-green/50 bg-trade-green/15 text-trade-green' : 'border-trade-red/50 bg-trade-red/15 text-trade-red'}`}>{x === 'BUY' ? 'Buy' : 'Sell'}</button>))}
      </div>
      {(drawing || setup) && (
        <div className="flex flex-wrap gap-2 mt-3">
          {drawing && <button type="button" className="text-xs font-semibold text-trade-blue flex items-center gap-1.5 py-1" onClick={() => {
            const s: Side = drawing.kind === 'buy' ? 'BUY' : 'SELL';
            fill(s, drawing.a.p, drawing.stop!, drawing.target!, null);
          }}><PencilRuler className="w-3.5 h-3.5" />Use my {drawing.kind === 'buy' ? 'Buy' : 'Sell'} drawing</button>}
          {setup && <button type="button" className="text-xs font-semibold text-trade-blue flex items-center gap-1.5 py-1" onClick={() => fill(setup.side, null, setup.stop, setup.target, 'Candle Range')}>
            <Target className="w-3.5 h-3.5" />Use the 4h {setup.side.toLowerCase()} setup</button>}
        </div>)}
      <div className="grid grid-cols-3 gap-2 mt-3">
        <Field label="Entry" value={entry} onChange={setEntry} placeholder="Market" />
        <Field label="Stop" value={stop} onChange={setStop} placeholder="Needed" />
        <Field label="Target" value={target} onChange={setTarget} placeholder="None" />
      </div>
      <div className="flex items-center gap-1 mt-2 text-xs text-text-secondary"><span className="mr-1">Target at</span>
        {[1, 2, 3].map((r) => <button key={r} type="button" disabled={!distance} onClick={() => setTarget(text(from + d * r * distance!))} className="px-2 py-1 rounded-md font-mono bg-trade-elevated hover:text-text-primary">{r}R</button>)}</div>
      <div className="text-xs text-text-secondary mt-3 min-h-[3rem] space-y-1">
        {bad ? <p>{bad}</p> : <>
          <p>{level === null ? `Fills now at ${quote(symbol, from)}` : `Waits as a ${side.toLowerCase()} ${kindOf(side, level, now).toLowerCase()} at ${quote(symbol, level)}`}{tp !== null && `, reward ${(Math.abs(tp - from) / distance!).toFixed(1)}R`}.</p>
          <p className={cost! > 10 ? 'text-trade-yellow' : ''}>Spread and slippage take {cost! < 1 ? 'under 1' : cost!.toFixed(0)}% of your risk{cost! > 10 ? '. That is a lot: this stop is small for this market.' : '.'}</p></>}
      </div>
      <button type="button" disabled={!!bad} onClick={() => onPlace({ side, level, stop: sl!, target: tp, setup: name })} className={`${side === 'BUY' ? 'btn-success' : 'btn-danger'} w-full mt-3`}>
        {side === 'BUY' ? 'Buy' : 'Sell'} {nice(symbol)}</button>
    </Card>
  );
};

const Running: React.FC<Props & { trade: PracticeTrade }> = ({ symbol, digits, now, slip, trade, onChange, onHalf, onClose, onCancel }) => {
  const waiting = trade.status === 'WAITING', show = (n: number | null) => (n === null ? '' : n.toFixed(digits));
  const [stop, setStop] = useState(show(trade.stop)), [target, setTarget] = useState(show(trade.target));
  useEffect(() => { setStop(show(trade.stop)); setTarget(show(trade.target)); }, [trade.id, trade.stop, trade.target]);       // eslint-disable-line react-hooks/exhaustive-deps
  const sl = read(stop), tp = read(target), r = waiting ? null : openR(trade, now, slip), d = trade.side === 'BUY' ? 1 : -1;
  // While it waits the stop belongs behind the entry. Once it runs, the stop may be anywhere price hasn't been yet.
  const out = d > 0 ? now[4] : now[4] + now[5], from = waiting ? trade.level! : out, changed = stop !== show(trade.stop) || target !== show(trade.target);
  const bad = target.trim() && tp === null ? 'The target isn\'t a number.' : wrong(trade.side, from, sl, tp);
  const safe = !waiting && d * (out - trade.entry!) > 0 && d * (trade.entry! - trade.stop) > 0;
  return (
    <Card title={waiting ? 'Waiting order' : 'Open trade'} icon={Crosshair} right={r !== null && <span className={`font-mono font-bold ${tone(r)}`}>{signed(r)}R</span>}>
      <p className="text-sm text-text-primary"><b className={d > 0 ? 'text-trade-green' : 'text-trade-red'}>{d > 0 ? 'Buy' : 'Sell'}{waiting && ` ${trade.kind.toLowerCase()}`}</b> {nice(symbol)} at <span className="font-mono">{quote(symbol, trade.entry ?? trade.level!)}</span></p>
      {r !== null && <p className={`text-sm font-mono mt-1 ${tone(r)}`}>{signed(r * trade.risk)}{trade.left < 1 && <span className="text-text-secondary font-sans"> with {Math.round(trade.left * 100)}% still open</span>}</p>}
      <div className="grid grid-cols-2 gap-2 mt-3"><Field label="Stop" value={stop} onChange={setStop} /><Field label="Target" value={target} onChange={setTarget} placeholder="None" /></div>
      {changed && <div className="mt-2">{bad && <p className="text-xs text-trade-yellow mb-2">{waiting || bad.includes('number') || sl === null ? bad : 'Price is already past that. Close the trade instead.'}</p>}
        <button type="button" disabled={!!bad} className="btn-primary w-full !py-2" onClick={() => onChange({ ...trade, stop: sl!, target: tp, ...(waiting ? { first_stop: sl! } : {}) })}>Move</button></div>}
      <div className="flex flex-wrap gap-2 mt-3">
        {waiting ? <button type="button" className="btn-ghost !py-2 flex-1" onClick={onCancel}>Cancel the order</button> : <>
          <button type="button" disabled={!safe} title="Stop to the entry" className="btn-ghost !py-2 !px-3 flex-1 whitespace-nowrap" onClick={() => onChange({ ...trade, stop: trade.entry! })}>Stop to entry</button>
          <button type="button" disabled={trade.left < 0.2} className="btn-ghost !py-2 !px-3 flex-1 whitespace-nowrap" onClick={onHalf}>Close half</button>
          <button type="button" className="btn-danger !py-2 w-full" onClick={onClose}>Close now</button></>}
      </div>
    </Card>
  );
};

export default Ticket;
