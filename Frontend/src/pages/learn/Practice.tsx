import React, { useCallback, useEffect, useRef, useState } from 'react';
import { RotateCcw, Target } from 'lucide-react';
import { desk } from '../../api/client';
import { burst, calm } from '../../components/life';
import { Card, nice, problem, quote, signed } from '../desk/shared';

type Row = [number, number, number, number, number];
type Side = 'BUY' | 'SELL';
interface Plan { stop: number; target: number; r: number; end: 'target' | 'stop' | 'time'; at: number }
interface Question {
  symbol: string; hours: number; before: Row[]; after: Row[]; range_from: number; sweep_from: number; high: number; low: number; entry: number;
  answer: Side | null; why: string; plan: Partial<Record<Side, Plan>>;
}
interface Score { asked: number; right: number; r: number; rules: number; streak: number; best: number }
const ZERO: Score = { asked: 0, right: 0, r: 0, rules: 0, streak: 0, best: 0 };
const UP = '#00e676', DOWN = '#ff3d57', BLUE = '#3b82f6', INK = '#f5f5f7', GREY = '#a0a0b0';
const SYMBOLS = ['ANY', 'XAUUSD', 'XAGUSD', 'BTCUSD', 'USA100', 'USDJPY'];

const Candles: React.FC<{ q: Question; shown: number; pick: Side | null }> = ({ q, shown, pick }) => {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(700);
  useEffect(() => { const o = new ResizeObserver(([e]) => setW(Math.max(280, e.contentRect.width))); o.observe(box.current!); return () => o.disconnect(); }, []);
  const H = 340, right = 66, small = w < 520;
  // The question itself fills the chart; the answer gets room only once it's playing.
  const before = small ? q.before.filter((r) => r[0] >= q.range_from - 4 * 900) : q.before;
  const extra = shown ? Math.max(24, shown) : 6, rows = [...before, ...q.after.slice(0, shown)], step = (w - right) / (before.length + extra);
  const plan = shown && pick ? q.plan[pick] : undefined;
  const all = [...rows.flatMap((r) => [r[2], r[3]]), ...(plan ? [plan.stop, plan.target] : [])], top = Math.max(...all), low = Math.min(...all), room = (top - low) * 0.07;
  const y = (v: number) => 14 + ((top + room - v) / (top - low + 2 * room)) * (H - 28), x = (i: number) => (i + 0.5) * step;
  const at = (t: number) => before.findIndex((r) => r[0] >= t);
  const c1 = at(q.range_from), c2 = at(q.sweep_from), end = before.length;
  const line = (v: number, color: string, name: string, from: number, dash?: string) => <g key={name}><line x1={from} x2={w - right} y1={y(v)} y2={y(v)} stroke={color} strokeWidth="1.5" strokeDasharray={dash} /><text x={w - right + 5} y={y(v) + 4} fontSize="11" fill={INK}>{name}</text></g>;
  return (
    <div ref={box}><svg width={w} height={H} role="img" aria-label={`${nice(q.symbol)} candles with the range high ${quote(q.symbol, q.high)} and low ${quote(q.symbol, q.low)}`} fontFamily="Inter, sans-serif">
      <rect x={c1 * step} y={0} width={(c2 - c1) * step} height={H} fill={BLUE} opacity="0.1" /><rect x={c2 * step} y={0} width={(end - c2) * step} height={H} fill="#fbbf24" opacity="0.08" />
      <text x={((c1 + c2) / 2) * step} y={12} fontSize="11" textAnchor="middle" fill={GREY}>Range</text><text x={((c2 + end) / 2) * step} y={12} fontSize="11" textAnchor="middle" fill={GREY}>Next {q.hours}h</text>
      {line(q.high, BLUE, 'High', c1 * step)}{line(q.low, BLUE, 'Low', c1 * step)}
      {plan && line(plan.stop, DOWN, 'Stop', end * step, '5 4')}
      {rows.map((r, i) => { const color = r[4] >= r[1] ? UP : DOWN; return <g key={r[0]}><line x1={x(i)} x2={x(i)} y1={y(r[2])} y2={y(r[3])} stroke={color} /><rect x={x(i) - step * 0.33} width={Math.max(1, step * 0.66)} y={y(Math.max(r[1], r[4]))} height={Math.max(1, Math.abs(y(r[1]) - y(r[4])))} fill={color} /></g>; })}
      <line x1={end * step} x2={end * step} y1={0} y2={H} stroke={GREY} strokeDasharray="3 4" />
    </svg></div>
  );
};

const Practice: React.FC = () => {
  const [symbol, setSymbol] = useState('ANY');
  const [hours, setHours] = useState(4);
  const [q, setQ] = useState<Question | null>(null);
  const [error, setError] = useState('');
  const [pick, setPick] = useState<Side | 'SKIP' | null>(null);
  const [shown, setShown] = useState(0);
  const [score, setScore] = useState<Score>(() => { try { return { ...ZERO, ...JSON.parse(localStorage.getItem('tf-practice') || '{}') }; } catch { return ZERO; } });
  const [busy, setBusy] = useState(false);
  const verdict = useRef<HTMLDivElement>(null);
  const turn = useRef(0);
  useEffect(() => { localStorage.setItem('tf-practice', JSON.stringify(score)); }, [score]);

  const next = useCallback(async () => {
    const mine = ++turn.current;
    setBusy(true); setError('');
    try {
      const s = symbol === 'ANY' ? SYMBOLS[1 + Math.floor(Math.random() * 5)] : symbol;
      const r = await desk.practice(s, hours);
      if (mine !== turn.current) return;
      setPick(null); setShown(0); setQ(r.data);
    } catch (e) { if (mine === turn.current) setError(problem(e, 'No practice candles right now. Is the backend running?')); }
    if (mine === turn.current) setBusy(false);
  }, [symbol, hours]);
  useEffect(() => { next(); }, [next]);

  const side = pick === 'BUY' || pick === 'SELL' ? pick : null;
  const plan = q && side ? q.plan[side] : undefined;
  const last = q ? (plan ? Math.min(plan.at + 1, q.after.length) : Math.min(48, q.after.length)) : 0;
  const done = pick !== null && shown >= last;
  useEffect(() => {
    if (!pick || shown >= last) return;
    if (calm()) { setShown(last); return; }
    const t = window.setTimeout(() => setShown((n) => n + 1), 55);
    return () => clearTimeout(t);
  }, [pick, shown, last]);

  const choose = (p: Side | 'SKIP') => {
    if (!q || pick || busy) return;
    const right = (p === 'SKIP' ? null : p) === q.answer, mine = p === 'SKIP' ? 0 : q.plan[p]?.r ?? 0;
    setPick(p);
    setScore((s) => ({ asked: s.asked + 1, right: s.right + (right ? 1 : 0), r: s.r + mine, rules: s.rules + (q.answer ? q.plan[q.answer]?.r ?? 0 : 0), streak: right ? s.streak + 1 : 0, best: Math.max(s.best, right ? s.streak + 1 : 0) }));
    if (right) burst(verdict.current);
  };
  const right = q && (side ?? null) === q.answer;
  return (
    <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_20rem] gap-5 items-start">
      <section className="glass p-4 sm:p-6 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <h2 className="text-lg font-bold text-text-primary">{q ? `${nice(q.symbol)}, ${q.hours}-hour range` : 'Practice'}</h2>
          <div className="flex gap-2">
            <select aria-label="Market" className="input !w-auto !py-1.5 text-sm" value={symbol} onChange={(e) => setSymbol(e.target.value)}>{SYMBOLS.map((s) => <option key={s} value={s}>{s === 'ANY' ? 'Any market' : nice(s)}</option>)}</select>
            <select aria-label="Range" className="input !w-auto !py-1.5 text-sm" value={hours} onChange={(e) => setHours(Number(e.target.value))}><option value={4}>4-hour</option><option value={1}>1-hour</option></select>
          </div>
        </div>
        {q ? <Candles q={q} shown={shown} pick={side} /> : <div className="h-[340px] flex items-center justify-center text-sm text-text-secondary text-center">{error || 'Picking a moment from the past…'}</div>}
        <div ref={verdict} className="mt-4 min-h-[7.5rem]" aria-live="polite">
          {q && !pick && (<>
            <p className="text-sm text-text-secondary mb-3">The yellow candle has just closed at {quote(q.symbol, q.before[q.before.length - 1][4])}. What do the Candle Range rules say?</p>
            <div className="flex flex-wrap gap-2">
              <button onClick={() => choose('BUY')} className="px-6 py-2.5 rounded-lg font-semibold bg-trade-green/15 text-trade-green hover:bg-trade-green/25 transition-colors">Buy</button>
              <button onClick={() => choose('SELL')} className="px-6 py-2.5 rounded-lg font-semibold bg-trade-red/15 text-trade-red hover:bg-trade-red/25 transition-colors">Sell</button>
              <button onClick={() => choose('SKIP')} className="btn-ghost">No trade</button>
            </div>
          </>)}
          {q && pick && (<>
            <p className={`text-lg font-bold ${right ? 'text-trade-green' : 'text-trade-red'}`}>{right ? 'Right by the rules' : `Not by the rules: ${q.answer ? q.answer.toLowerCase() : 'no trade'}`}</p>
            <p className="text-sm text-text-secondary mt-1">{q.why}</p>
            {done && side && (plan ? <p className="text-sm mt-2 text-text-primary">Your {side.toLowerCase()} {plan.end === 'target' ? 'reached the target' : plan.end === 'stop' ? 'hit the stop' : 'was closed after 24 hours'}: <b className={plan.r >= 0 ? 'text-trade-green' : 'text-trade-red'}>{signed(plan.r)}R</b> after costs.{right && plan.r < 0 ? ' A good trade with a losing result.' : !right && plan.r > 0 ? ' Lucky: it won without a setup.' : ''}</p>
              : <p className="text-sm mt-2 text-text-primary">From this price that side had no sensible stop and target, so it counts as 0R.</p>)}
            {done && <button onClick={next} disabled={busy} className="btn-primary mt-3">{busy ? 'Loading…' : 'Next one'}</button>}
          </>)}
          {error && q && <p className="text-xs text-trade-yellow mt-2">{error}</p>}
        </div>
      </section>
      <Card title="Your score" icon={Target} right={score.asked > 0 && <button onClick={() => setScore(ZERO)} className="text-xs text-text-secondary hover:text-text-primary flex items-center gap-1"><RotateCcw className="w-3 h-3" />Reset</button>}>
        <p className="text-4xl font-bold text-text-primary">{score.asked ? Math.round((100 * score.right) / score.asked) : 0}%</p>
        <p className="text-sm text-text-secondary">{score.right} of {score.asked} right by the rules</p>
        <dl className="mt-4 text-sm space-y-2">
          {[['In a row', String(score.streak)], ['Best run', String(score.best)], ['Your trades', `${signed(score.r)}R`], ['Always following the rules', `${signed(score.rules)}R`]].map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-text-secondary">{k}</dt><dd className="font-mono text-text-primary">{v}</dd></div>)}
        </dl>
        <p className="text-xs text-text-secondary mt-4 pt-3 border-t border-trade-border">Real candles from your broker's history. The score is about reading the setup correctly. The rules themselves lose a little after costs, so don't expect the R to climb.</p>
      </Card>
    </div>
  );
};

export default Practice;
