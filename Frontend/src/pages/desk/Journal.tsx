import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { BookOpenCheck, TrendingUp } from 'lucide-react';
import { desk, kept } from '../../api/client';
import { Grow, Loading, Num } from '../../components/life';
import { Card, local, nice, problem, signed, tone } from './shared';
import { LearnedCard, NoteCell } from './Learned';
import type { Group, Journal, Trade } from './shared';

/** The result of the closed trades added up, oldest first. Hover or touch it to read one trade. */
export const Curve: React.FC<{ trades: Pick<Trade, 'closed' | 'profit' | 'side' | 'symbol'>[]; title?: string; unit?: string }> = ({ trades, title = 'Your result, trade by trade', unit = '' }) => {
  const [on, setOn] = useState<number | null>(null);
  const done = trades.filter((t) => t.closed).sort((a, b) => a.closed!.localeCompare(b.closed!));
  if (done.length < 2) return null;
  let sum = 0;
  const points = [0, ...done.map((t) => (sum += t.profit))];
  const low = Math.min(...points), high = Math.max(...points), W = 1000, H = 200;
  const x = (i: number) => (i / (points.length - 1)) * W, y = (v: number) => 12 + (1 - (v - low) / (high - low || 1)) * (H - 24);
  const line = points.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const move = (e: React.PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    setOn(Math.round(Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)) * (points.length - 1)));
  };
  const t = on ? done[on - 1] : null;
  return (
    <Card title={title} icon={TrendingUp} right={<span className={`font-mono font-bold ${tone(points.at(-1)!)}`}>{signed(points.at(-1)!)}{unit}</span>}>
      <div className="flex gap-3">
        <div className="flex flex-col justify-between py-1 text-[.7rem] font-mono text-text-secondary text-right"><span>{signed(high)}{unit}</span><span>{signed(low)}{unit}</span></div>
        <div className="relative flex-1 h-44 min-w-0 touch-pan-y" onPointerMove={move} onPointerDown={move} onPointerLeave={() => setOn(null)}>
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="absolute inset-0 w-full h-full" role="img" aria-label={`Total ${signed(points.at(-1)!)} after ${done.length} trades`}>
            <defs><linearGradient id="tf-curve" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3b82f6" stopOpacity=".25" /><stop offset="1" stopColor="#3b82f6" stopOpacity="0" /></linearGradient></defs>
            <path d={`${line}L${W} ${H}L0 ${H}Z`} fill="url(#tf-curve)" />
            <line x1="0" x2={W} y1={y(0)} y2={y(0)} stroke="#64748b" strokeDasharray="4 6" vectorEffect="non-scaling-stroke" />
            <path d={line} pathLength={1} className="tf-draw" fill="none" stroke="#3b82f6" strokeWidth="2" strokeLinejoin="round" />
          </svg>
          {on !== null && <>
            <span className="absolute inset-y-0 w-px bg-text-tertiary" style={{ left: `${(x(on) / W) * 100}%` }} />
            <span className="absolute w-2.5 h-2.5 -ml-[5px] -mt-[5px] rounded-full bg-trade-blue ring-2 ring-trade-card" style={{ left: `${(x(on) / W) * 100}%`, top: `${(y(points[on]) / H) * 100}%` }} />
            <span className="absolute top-0 z-10 rounded-lg bg-trade-elevated border border-trade-border-hover px-3 py-2 text-xs whitespace-nowrap pointer-events-none"
              style={on > points.length / 2 ? { right: `${100 - (x(on) / W) * 100 + 2}%` } : { left: `${(x(on) / W) * 100 + 2}%` }}>
              {t ? <><span className="block text-text-primary">{t.side} {nice(t.symbol)}, {local(t.closed!).toLocaleDateString([], { day: 'numeric', month: 'short' })}</span>
                <span className="block text-text-secondary font-mono">{signed(t.profit)}{unit}, total {signed(points[on])}{unit}</span></> : <span className="text-text-secondary">Start</span>}
            </span></>}
        </div>
      </div>
    </Card>
  );
};

export const GroupTable: React.FC<{ title: string; rows: Group[] }> = ({ title, rows }) => (
  <div className="glass tf-lift p-5">
    <h3 className="text-sm font-bold text-text-primary mb-3">{title}</h3>
    {rows.length === 0 ? <p className="text-sm text-text-secondary">No trades yet.</p> : (
      <table className="w-full text-sm">
        <thead><tr className="text-text-secondary text-xs text-left"><th className="font-medium" /><th className="font-medium text-right">Trades</th><th className="font-medium text-right">Won</th><th className="font-medium text-right">Average</th></tr></thead>
        <tbody>{rows.map((g) => (
          <tr key={g.name} className="border-t border-trade-border"><td className="py-2 pr-3 text-text-primary">{nice(g.name)}<span className="block mt-1.5"><Grow part={g.win / 100} className="bg-trade-blue" /></span></td>
            <td className="text-right font-mono">{g.trades}</td><td className="text-right font-mono">{g.win}%</td>
            <td className={`text-right font-mono ${tone(g.avg_r)}`}>{g.avg_r === null ? '-' : `${signed(g.avg_r)}R`}</td></tr>
        ))}</tbody>
      </table>
    )}
  </div>
);

const JournalTab: React.FC = () => {
  const [data, setData] = useState<Journal | null>(() => kept.get('journal') ?? null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    try {
      const fresh = (await desk.journal()).data;
      kept.set('journal', fresh);
      setData(fresh);
      setError('');
    } catch (err) {
      setError(problem(err, 'The journal could not load. Is the backend running?'));
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  const save = async (t: Trade, change: Partial<Pick<Trade, 'setup' | 'flow' | 'followed_plan' | 'note'>>) => {
    try {
      const { read } = (await desk.tag({ ids: t.ids, ...change })).data;
      if ('note' in change && read?.length) toast.success(`TradeForge noted: ${read.join(', ')}`);
      load();
    } catch (err) {
      toast.error(problem(err, 'Not saved'));
    }
  };
  if (!data) return error ? <p className="text-trade-red">{error}</p> : <Loading />;
  const s = data.stats;
  return (
    <div className="space-y-5 tf-in">
      {error && <p className="text-sm text-trade-red">{error}</p>}
      {data.note && <p className="text-sm text-trade-yellow">{data.note}</p>}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {([['Closed trades', s.closed, (n: number) => String(Math.round(n)), null], ['Result', s.profit, signed, s.profit],
          ['Won', s.win, (n: number) => `${Math.round(n)}%`, null], ['Average per trade', s.avg_r, (n: number) => `${signed(n)}R`, s.avg_r]] as const).map(([label, value, show, n]) => (
          <div key={label} className="glass tf-lift p-4 sm:p-5"><p className="text-xs text-text-secondary">{label}</p>
            <p className={`text-xl sm:text-2xl font-bold font-mono mt-1 ${n === null ? 'text-text-primary' : tone(n)}`}>{value === null ? '-' : <Num value={value} show={show} />}</p></div>
        ))}
      </div>
      <LearnedCard changed={data} />
      <Curve trades={data.trades} />
      {s.closed > 0 && s.closed < 50 && <p className="text-sm text-text-secondary">{50 - s.closed} more trades before these numbers say much. R is your result divided by what you risked.</p>}
      {s.extra_trades > 0 && <p className="text-sm text-trade-yellow">You took {s.extra_trades} trade{s.extra_trades > 1 ? 's' : ''} over your daily maximum. Together: {signed(s.extra_profit)}.</p>}
      {s.no_stop > 0 && <p className="text-sm text-trade-yellow">{s.no_stop} trade{s.no_stop > 1 ? 's' : ''} had no stop loss, so the R is unknown.</p>}
      <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-5">
        <GroupTable title="Does order flow help your Candle Range trades?" rows={s.range_by_flow} />
        <GroupTable title="By setup" rows={s.by_setup} />
        <GroupTable title="By market" rows={s.by_symbol} />
        <GroupTable title="By time you entered" rows={s.by_time} />
        <GroupTable title="By discipline" rows={s.by_plan} />
      </div>
      <Card title="Your trades" icon={BookOpenCheck}>
        {data.trades.length === 0 ? <p className="text-sm text-text-secondary">No hand-made trades in the last 90 days on this MT5 account. Trades you place show up here by themselves.</p> : (
          <div className="overflow-x-auto"><table className="w-full text-sm min-w-[56rem]">
            <thead><tr className="text-text-secondary text-xs text-left">
              {['Opened', 'Trade', 'Result', 'Setup', 'Order flow', 'Followed plan', 'Note'].map((h) => <th key={h} className="font-medium py-1 pr-3">{h}</th>)}</tr></thead>
            <tbody>{data.trades.map((t) => (
              <tr key={t.ids[0]} className="border-t border-trade-border align-middle hover:bg-trade-elevated/40 transition-colors">
                <td className="py-2 pr-3 text-text-secondary whitespace-nowrap">{local(t.opened).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</td>
                <td className="pr-3 whitespace-nowrap"><span className={t.side === 'BUY' ? 'text-trade-green' : 'text-trade-red'}>{t.side}</span> {nice(t.symbol)} <span className="font-mono text-text-secondary">{t.lots}</span></td>
                <td className={`pr-3 font-mono whitespace-nowrap ${tone(t.profit)}`}>{signed(t.profit)}{t.closed ? (t.r !== null && ` (${signed(t.r)}R)`) : ' open'}</td>
                <td className="pr-3"><select aria-label="Setup" className="input py-1" value={t.setup ?? ''} onChange={(e) => save(t, { setup: e.target.value || null })}>
                  <option value="">Choose</option>{data.setups.map((x) => <option key={x}>{x}</option>)}</select></td>
                <td className="pr-3"><select aria-label="Order flow" className="input py-1" value={t.flow ?? ''} onChange={(e) => save(t, { flow: e.target.value || null })}>
                  <option value="">Choose</option>{data.flow.map((x) => <option key={x}>{x}</option>)}</select></td>
                <td className="pr-3"><select aria-label="Followed plan" className="input py-1" value={t.followed_plan === null ? '' : String(t.followed_plan)}
                  onChange={(e) => save(t, { followed_plan: e.target.value === '' ? null : e.target.value === 'true' })}>
                  <option value="">Choose</option><option value="true">Yes</option><option value="false">No</option></select></td>
                <td><NoteCell note={t.note ?? ''} max={2000} read={t.habits} onSave={(note) => save(t, { note })} /></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Card>
    </div>
  );
};

export default JournalTab;
