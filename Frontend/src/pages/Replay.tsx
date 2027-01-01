import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { useSearchParams } from 'react-router-dom';
import { Dices, History, Play, RotateCcw, Trash2 } from 'lucide-react';
import { desk } from '../api/client';
import { Loading, Num } from '../components/life';
import { Pill, SYMBOLS, recall } from './chart/common';
import { forget } from './chart/drawing';
import { Curve, GroupTable } from './desk/Journal';
import { Card, nice, num, problem, signed, tone, type Group } from './desk/shared';
import { done, results, type PracticeTrade } from './replay/engine';
import Session from './replay/Session';
import { drawingsOf, moment, type Overview, type Replay as Saved } from './replay/types';

type Row = PracticeTrade & { symbol: string };
const dayOf = (t: number) => { const d = new Date(t * 1000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

const groups = (rows: Row[], name: (t: Row) => string | null): Group[] => {
  const by = new Map<string, Row[]>();
  rows.forEach((t) => { const k = name(t); if (k) by.set(k, [...(by.get(k) ?? []), t]); });
  return [...by].map(([k, list]) => { const r = results(list); return { name: k, trades: r.n, win: Math.round(r.won), profit: r.total, avg_r: r.avg }; }).sort((a, b) => b.trades - a.trades);
};

const Results: React.FC<{ sessions: Saved[] }> = ({ sessions }) => {
  const [only, setOnly] = useState('');
  const everything: Row[] = sessions.flatMap((s) => done(s.trades).map((t) => ({ ...t, symbol: s.symbol })));
  const known = SYMBOLS.filter((x) => everything.some((t) => t.symbol === x)), rows = known.includes(only) ? everything.filter((t) => t.symbol === only) : everything, r = results(rows);
  if (!everything.length) return null;
  const order = [...rows].sort((a, b) => a.closed! - b.closed!);
  const say = r.n < 50 ? `${50 - r.n} more trades before these numbers say much.`
    : r.avg <= 0 ? 'So far this loses money after costs. Look below for the setups and hours that lose the most.'
      : r.t >= 2 ? 'This is better than luck usually manages. Now see if it also holds on your demo.' : 'You are ahead, but luck alone can still do this. Keep going before you trust it.';
  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-xl font-bold text-text-primary">Your practice results</h2>
        {known.length > 1 && <div className="flex flex-wrap gap-1"><Pill on={!known.includes(only)} onClick={() => setOnly('')}>All</Pill>{known.map((x) => <Pill key={x} on={x === only} onClick={() => setOnly(x)}>{nice(x)}</Pill>)}</div>}</div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {([['Trades', r.n, (n: number) => String(Math.round(n)), null, null], ['Average per trade', r.avg, (n: number) => `${signed(n)}R`, r.avg, `${signed(r.total)}R in all`],
          ['Won', r.won, (n: number) => `${Math.round(n)}%`, null, r.needed === null ? null : `${Math.round(r.needed)}% needed to break even`],
          ['Worst run', r.fall, (n: number) => `${n > 0 ? '-' : ''}${num(n)}R`, null, r.factor === null ? null : `profit factor ${num(r.factor)}`]] as const).map(([label, value, show, n, more]) => (
          <div key={label} className="glass tf-lift p-4 sm:p-5"><p className="text-xs text-text-secondary">{label}</p>
            <p className={`text-xl sm:text-2xl font-bold font-mono mt-1 ${n === null ? 'text-text-primary' : tone(n)}`}><Num value={value} show={show} /></p>{more && <p className="text-xs text-text-secondary mt-1">{more}</p>}</div>))}
      </div>
      <p className="text-sm text-text-secondary">{say} Spread and slippage are in every result. The overnight fee isn't, so trades held for days look a little better than they would be.</p>
      <Curve trades={order.map((t) => ({ closed: new Date(t.closed! * 1000).toISOString(), profit: t.r!, side: t.side, symbol: t.symbol }))} title="Practice result, trade by trade" unit="R" />
      <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-5">
        <GroupTable title="By setup" rows={groups(rows, (t) => t.setup ?? 'Not said')} />
        <GroupTable title="By market" rows={groups(rows, (t) => t.symbol)} />
        <GroupTable title="By time you entered" rows={groups(rows, (t) => { const h = Math.floor(new Date(t.opened! * 1000).getHours() / 4) * 4; return `${String(h).padStart(2, '0')}:00 to ${String(h + 4).padStart(2, '0')}:00`; })} />
        <GroupTable title="By discipline" rows={groups(rows, (t) => (t.followed_plan === null ? null : t.followed_plan ? 'Followed the plan' : 'Broke the plan'))} />
      </div>
    </section>
  );
};

const Replay: React.FC = () => {
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState('');
  const [form, setForm] = useState(() => recall('tf-replay-new', { symbol: 'XAUUSD', surprise: true, hide: true, balance: '10000', risk: '1' }));
  const [day, setDay] = useState('');
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { setData((await desk.replays()).data); setError(''); } catch (e) { setError(problem(e, 'Your replays could not load. Is the backend running?')); }
  }, []);
  useEffect(() => { load(); }, [load]);
  // MT5 is still handing over its 5-minute candles: look again until it is done.
  const open = data?.sessions.find((s) => s.id === params.get('s')), loading = !!data?.loading && !open;
  useEffect(() => { if (!loading) return; const t = setInterval(load, 5000); return () => clearInterval(t); }, [loading, load]);
  useEffect(() => { localStorage.setItem('tf-replay-new', JSON.stringify(form)); }, [form]);

  const begin = async (what: { symbol: string; at: number | null; hide_date: boolean; balance: number; risk_percent: number }) => {
    setBusy(true);
    try {
      const s: Saved = (await desk.startReplay(what)).data;
      setData((d) => d && { ...d, sessions: [s, ...d.sessions] });
      setParams({ s: s.id });
    } catch (e) { toast.error(problem(e, 'The replay could not start.')); }
    setBusy(false);
  };
  const remove = async (s: Saved) => {
    setSure(null);
    try { await desk.removeReplay(s.id); forget(drawingsOf(s.id)); setData((d) => d && { ...d, sessions: d.sessions.filter((x) => x.id !== s.id) }); }
    catch (e) { toast.error(problem(e, 'Not deleted')); }
  };

  if (!data) return error ? <p className="text-trade-red">{error}</p> : <Loading />;
  if (open) return <Session key={open.id} replay={open} onLeave={(r) => { setData({ ...data, sessions: data.sessions.map((x) => (x.id === r.id ? r : x)) }); setParams({}); load(); }} />;

  const market = data.markets.find((m) => m.symbol === form.symbol), ready = !!market?.from, balance = Number(form.balance), risk = Number(form.risk);
  const bad = !(balance > 0) ? 'Fill in a practice balance.' : !(risk > 0 && risk <= 10) ? 'Risk between 0.1 and 10% a trade.' : !form.surprise && !day ? 'Pick a day.' : null;
  return (
    <div className="space-y-8">
      <div><h1 className="text-3xl sm:text-4xl font-bold text-text-primary">Chart <span className="gradient-text">replay</span></h1>
        <p className="text-sm text-text-secondary mt-1.5">Go back in time, move candle by candle and practise trades. Nothing here touches your account or your journal, but TradeForge learns from it.</p></div>
      <div className="grid grid-cols-1 lg:grid-cols-[24rem_minmax(0,1fr)] gap-5 items-start tf-in">
        <Card title="New replay" icon={History}>
          <div className="flex flex-wrap gap-1" role="group" aria-label="Market">{SYMBOLS.map((x) => <Pill key={x} on={x === form.symbol} onClick={() => setForm({ ...form, symbol: x })}>{nice(x)}</Pill>)}</div>
          <div className="grid grid-cols-2 gap-2 mt-4" role="group" aria-label="Where to start">
            {([[true, 'Surprise me'], [false, 'Pick a day']] as const).map(([v, name]) => <button key={name} type="button" aria-pressed={form.surprise === v} onClick={() => setForm({ ...form, surprise: v })}
              className={`py-2 rounded-lg text-sm font-semibold border transition-colors ${form.surprise === v ? 'border-trade-blue/50 bg-trade-blue/15 text-text-primary' : 'border-trade-border text-text-secondary hover:text-text-primary'}`}>{name}</button>)}
          </div>
          {form.surprise ? <label className="flex items-center gap-2 text-sm text-text-secondary mt-3 cursor-pointer"><input type="checkbox" checked={form.hide} onChange={(e) => setForm({ ...form, hide: e.target.checked })} />Hide the date, so you can't remember what happened</label>
            : <><input type="date" aria-label="Day" className="input mt-3" style={{ colorScheme: 'dark' }} value={day} min={market?.from ? dayOf(market.from + 86400) : undefined} max={market?.to ? dayOf(market.to) : undefined} onChange={(e) => setDay(e.target.value)} />
              {market?.fine_from && <p className="text-xs text-text-secondary mt-2">From {new Date(market.fine_from * 1000).toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' })} on you move in 5-minute steps, before that in 15-minute steps.</p>}</>}
          <div className="grid grid-cols-2 gap-3 mt-4">
            <label className="text-xs text-text-secondary">Practice balance<input inputMode="decimal" className="input mt-1 font-mono" value={form.balance} onChange={(e) => setForm({ ...form, balance: e.target.value })} /></label>
            <label className="text-xs text-text-secondary">Risk a trade, %<input inputMode="decimal" className="input mt-1 font-mono" value={form.risk} onChange={(e) => setForm({ ...form, risk: e.target.value })} /></label>
          </div>
          <button type="button" disabled={busy || !ready || !!bad} className="btn-primary w-full mt-4" onClick={() => begin({ symbol: form.symbol, at: form.surprise ? null : new Date(`${day}T00:00`).getTime() / 1000, hide_date: form.surprise && form.hide, balance, risk_percent: risk })}>
            {form.surprise ? <Dices className="w-4 h-4" /> : <Play className="w-4 h-4" />}{busy ? 'Starting…' : 'Start'}</button>
          <p className="text-xs text-text-secondary mt-3 min-h-[1rem]">{!ready ? (data.loading ? 'Reading old candles from MT5. The first time takes a few minutes.' : 'No old candles yet. Open MT5 and refresh this page.') : bad ?? (data.loading ? 'More detailed 5-minute candles are still coming in from MT5. You can start already.' : '')}</p>
        </Card>
        <Card title="Your replays" icon={RotateCcw}>
          {!data.sessions.length ? <p className="text-sm text-text-secondary">None yet. Each replay is saved as you go, so you can stop and carry on later.</p> : (
            <ul className="divide-y divide-trade-border max-h-[26rem] overflow-y-auto -mr-2 pr-2">{data.sessions.map((s) => {
              const r = results(s.trades), hide = s.hide_date && !s.finished;
              return (
                <li key={s.id} className="py-3 flex flex-wrap items-center gap-x-4 gap-y-2">
                  <div className="flex-1 min-w-[10rem]"><p className="text-sm font-semibold text-text-primary">{nice(s.symbol)} <span className="font-normal text-text-secondary">{s.finished ? 'finished' : 'in progress'}</span></p>
                    <p className="text-xs text-text-secondary mt-0.5">{hide ? 'Date hidden' : moment(s.start, false)}, {Math.max(1, Math.round((s.at - s.start) / 86400))} {Math.round((s.at - s.start) / 86400) > 1 ? 'days' : 'day'} played</p></div>
                  <p className="text-right text-xs text-text-secondary w-24">{r.n} {r.n === 1 ? 'trade' : 'trades'}<span className={`block font-mono text-sm ${tone(r.total)}`}>{signed(r.total)}R</span></p>
                  <div className="flex items-center gap-1">
                    <button type="button" className="btn-ghost !py-1.5 !px-3 text-xs" onClick={() => setParams({ s: s.id })}>{s.finished ? 'Look back' : 'Continue'}</button>
                    {s.finished && <button type="button" disabled={busy} title="Play the same days again" aria-label="Play again" className="p-2 text-text-secondary hover:text-text-primary" onClick={() => begin({ symbol: s.symbol, at: s.start, hide_date: false, balance: s.balance, risk_percent: s.risk_percent })}><RotateCcw className="w-4 h-4" /></button>}
                    {sure === s.id ? <button type="button" className="text-xs font-semibold text-trade-red p-2" onClick={() => remove(s)} onBlur={() => setSure(null)}>Delete?</button>
                      : <button type="button" title="Delete" aria-label="Delete" className="p-2 text-text-secondary hover:text-trade-red" onClick={() => setSure(s.id)}><Trash2 className="w-4 h-4" /></button>}
                  </div>
                </li>);
            })}</ul>)}
        </Card>
      </div>
      <Results sessions={data.sessions} />
    </div>
  );
};

export default Replay;
