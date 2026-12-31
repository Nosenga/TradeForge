import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { Beaker, BookOpenCheck, CalendarClock, Clock, Crosshair, Newspaper, Search, Settings2, Target } from 'lucide-react';
import { desk } from '../api/client';

// ------------------------------------------------------------------ shapes from /api/v1/desk

interface Day {
  status: 'OK' | 'GOAL' | 'GOAL_OPEN' | 'LIMIT' | 'MAX_TRADES';
  text: string; can_trade: boolean; banked: number; floating: number; total: number; goal: number | null; limit: number;
  risk: number; left_to_goal: number | null; left_to_limit: number; taken: number; open: number;
  goal_note: string | null; goal_check: { level: 'ok' | 'low' | 'high'; text: string } | null;
}
interface Settings { goal: number; goal_currency: string; risk_percent: number; loss_percent: number; max_trades: number; range_alerts: boolean }
interface Setup { side: 'BUY' | 'SELL'; entry: number; sl: number; mid: number; target: number; at: number; done: boolean }
interface Range {
  hours: number; state: 'WAIT' | 'NO_TRADE' | 'SWEEPING' | 'FORMING'; side: 'BUY' | 'SELL' | null; high: number; low: number;
  price: number; closes_in: number; setup: Setup | null;
}
interface Today {
  sessions: { name: string; open: boolean; opens: string; closes: string }[];
  news: { ok: boolean; events: { title: string; currency: string; time: string }[] };
  symbols: string[]; connected: boolean; error?: string; settings: Settings; day?: Day;
  account?: { login: number; currency: string; trade_mode: string; balance: number };
  btc_trend?: { above: boolean; close: number; average: number } | null;
  ranges?: { symbol: string; note: string | null; ranges: Range[] }[];
}
interface LotPlan {
  lots: number; loss: number; percent: number; too_big: boolean; entry: number; currency: string; over_limit: boolean;
  targets: { r: number; price: number; lots: number; profit: number }[]; full_profit: number; not_split: boolean;
  warning: string | null; goal_price: number | null; goal_r: number | null; day: Day;
}
interface Group { name: string; trades: number; win: number; profit: number; avg_r: number | null }
interface Trade {
  ids: number[]; symbol: string; side: string; lots: number; parts: number; entry: number; exit: number | null; opened: string;
  closed: string | null; profit: number; r: number | null; setup: string | null; flow: string | null; followed_plan: boolean | null;
  note: string | null;
}
interface Journal {
  note: string | null; setups: string[]; flow: string[]; trades: Trade[];
  stats: {
    closed: number; profit: number; win: number | null; avg_r: number | null; no_stop: number; extra_trades: number; extra_profit: number;
    by_setup: Group[]; range_by_flow: Group[]; by_symbol: Group[]; by_time: Group[]; by_plan: Group[];
  };
}
interface LabStats { n: number; avg: number; t: number; win: number }
interface LabTest {
  recipe: string; symbol: string; verdict: 'PASS' | 'CLOSE' | 'FAIL'; why: string[]; exam: LabStats; windows: LabStats[];
  older: (LabStats & { from: string }) | null; days_per_trade: number | null;
}
interface Finder { ai: string[]; note: string | null; last: string | null; log: { at: string; title: string; url: string; result: string }[] }
interface Lab {
  updated: string | null; exams: number; pass_mark: number; running: boolean; job: 'test' | 'find' | 'read' | null; failed: boolean; tests: LabTest[];
  frozen: { recipe: string; symbol: string; status: string; from?: string | null; weight?: number; forward: LabStats }[];
  recipes: Record<string, { name: string; about: string; source: string; url: string | null; kind: 'built_in' | 'web' | 'mix'; missing: string[] }>;
  finder: Finder;
}

const NAMES: Record<string, string> = { XAUUSD: 'Gold', XAGUSD: 'Silver', BTCUSD: 'Bitcoin', USA100: 'NAS100', '#BTCUSD': 'Bitcoin' };
const nice = (s: string) => NAMES[s] ?? s;
const num = (n: number, d = 2) => n.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const price = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 5 });
const signed = (n: number) => `${n > 0 ? '+' : n < 0 ? '-' : ''}${num(Math.abs(n))}`;
const tone = (n: number | null) => (n === null || n === 0 ? 'text-text-secondary' : n > 0 ? 'text-trade-green' : 'text-trade-red');
const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
const when = (iso: string) => {
  const d = new Date(iso);
  return d.toDateString() === new Date().toDateString() ? clock(iso) : `${d.toLocaleDateString([], { weekday: 'short' })} ${clock(iso)}`;
};
// The API sends journal times in UTC without a zone.
const local = (utc: string) => new Date(utc.endsWith('Z') ? utc : `${utc}Z`);
const problem = (err: any, fallback: string) => {
  const d = err?.response?.data?.detail;
  return typeof d === 'string' ? d : fallback;
};

const Card: React.FC<{ title: string; icon: React.ElementType; right?: React.ReactNode; children: React.ReactNode; className?: string }> = (
  { title, icon: Icon, right, children, className = '' }) => (
  <section className={`glass p-5 sm:p-6 min-w-0 ${className}`}>
    <div className="flex items-center justify-between gap-3 mb-4">
      <h2 className="text-base font-bold text-text-primary flex items-center gap-2"><Icon className="w-4 h-4 text-trade-blue" />{title}</h2>
      {right}
    </div>
    {children}
  </section>
);

// ------------------------------------------------------------------ today

const MOOD: Record<Day['status'], string> = {
  OK: 'border-trade-blue/40', GOAL: 'border-trade-green/60', GOAL_OPEN: 'border-trade-green/60', LIMIT: 'border-trade-red/60',
  MAX_TRADES: 'border-trade-yellow/50',
};
const HEAD: Record<Day['status'], string> = {
  OK: 'You can trade', GOAL: 'Goal reached', GOAL_OPEN: 'Goal in reach', LIMIT: 'Stop for today', MAX_TRADES: 'No new trades today',
};

const DayCard: React.FC<{ day: Day; currency: string }> = ({ day, currency }) => {
  // One line from the loss limit (left) to the goal (right), with today's result on it.
  const goal = day.goal || day.limit;
  const at = Math.min(100, Math.max(0, ((day.total + day.limit) / (goal + day.limit || 1)) * 100));
  const zero = (day.limit / (goal + day.limit || 1)) * 100;
  return (
    <section className={`glass p-5 sm:p-6 ${MOOD[day.status]}`} aria-live="polite">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-text-primary">{HEAD[day.status]}</h2>
          <p className="text-text-secondary text-sm mt-1">{day.text}</p>
        </div>
        <div className="sm:text-right">
          <p className={`text-3xl font-bold font-mono ${tone(day.total)}`}>{signed(day.total)}</p>
          <p className="text-text-secondary text-xs">{currency} today{day.open > 0 && `, ${signed(day.floating)} still open`}</p>
        </div>
      </div>
      <div className="relative h-2 rounded-full bg-trade-border mt-6">
        <div className={`absolute h-2 rounded-full ${day.total >= 0 ? 'bg-trade-green' : 'bg-trade-red'}`}
          style={{ left: `${Math.min(at, zero)}%`, width: `${Math.abs(at - zero)}%` }} />
        <div className="absolute -top-1 h-4 w-px bg-text-secondary" style={{ left: `${zero}%` }} />
      </div>
      <div className="flex justify-between text-xs text-text-secondary mt-2 font-mono">
        <span>Limit -{num(day.limit)}</span>
        <span>{day.goal ? `Goal +${num(day.goal)}` : 'No goal set'}</span>
      </div>
      {(day.goal_note || day.goal_check) && (
        <p className={`text-sm mt-4 ${day.goal_note || day.goal_check!.level !== 'ok' ? 'text-trade-yellow' : 'text-text-secondary'}`}>
          {day.goal_note || day.goal_check!.text}
        </p>
      )}
    </section>
  );
};

const LotCard: React.FC<{ symbols: string[]; preset: { symbol: string; side: 'BUY' | 'SELL'; stop: number; key: number } | null }> = ({ symbols, preset }) => {
  const [form, setForm] = useState({ symbol: symbols[0], side: 'BUY' as 'BUY' | 'SELL', entry: '', stop: '', split: 'runner' });
  const [plan, setPlan] = useState<LotPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: string, v: string) => { setPlan(null); setForm((f) => ({ ...f, [k]: v })); };

  useEffect(() => {
    if (preset) {
      setPlan(null);
      setForm((f) => ({ ...f, symbol: preset.symbol, side: preset.side, stop: String(preset.stop), entry: '' }));
    }
  }, [preset]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await desk.lot({ symbol: form.symbol, side: form.side, stop: Number(form.stop), split: form.split,
        ...(form.entry ? { entry: Number(form.entry) } : {}) });
      setPlan(res.data);
    } catch (err) {
      toast.error(problem(err, 'Could not work out the lot size'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Lot size" icon={Crosshair}>
      <form onSubmit={submit} className="grid grid-cols-2 gap-3" id="lot">
        <label className="text-xs text-text-secondary">Symbol
          <select className="input mt-1" value={form.symbol} onChange={(e) => set('symbol', e.target.value)}>
            {symbols.map((s) => <option key={s} value={s}>{nice(s)}</option>)}
          </select>
        </label>
        <label className="text-xs text-text-secondary">Side
          <select className="input mt-1" value={form.side} onChange={(e) => set('side', e.target.value)}>
            <option value="BUY">Buy</option><option value="SELL">Sell</option>
          </select>
        </label>
        <label className="text-xs text-text-secondary">Entry (empty = now)
          <input className="input mt-1 font-mono" type="number" step="any" min="0" value={form.entry} onChange={(e) => set('entry', e.target.value)} />
        </label>
        <label className="text-xs text-text-secondary">Stop loss
          <input className="input mt-1 font-mono" type="number" step="any" min="0" required value={form.stop} onChange={(e) => set('stop', e.target.value)} />
        </label>
        <label className="text-xs text-text-secondary col-span-2">Split over TP1 / TP2 / TP3
          <select className="input mt-1" value={form.split} onChange={(e) => set('split', e.target.value)}>
            <option value="runner">20 / 30 / 50% (lets it run)</option>
            <option value="thirds">A third each</option>
            <option value="early">50 / 30 / 20% (earns less)</option>
            <option value="tp3">All at TP3 (best average)</option>
            <option value="tp2">All at TP2</option>
          </select>
        </label>
        <button className="btn-primary col-span-2" disabled={busy}>{busy ? 'Working it out…' : 'Get lot size'}</button>
      </form>
      {plan && (
        <div className="mt-5 space-y-3">
          <div className="flex items-end justify-between">
            <p className="text-3xl font-bold font-mono text-text-primary">{plan.lots} <span className="text-sm font-sans text-text-secondary">lots</span></p>
            <p className="text-sm text-text-secondary text-right">Loses {plan.currency} {num(plan.loss)} at the stop<br />({plan.percent}% of your balance)</p>
          </div>
          {plan.too_big && <p className="text-sm text-trade-red">Skip this one or use a closer stop: even the smallest lot risks more than your plan.</p>}
          {plan.over_limit && <p className="text-sm text-trade-red">This could take you past today's loss limit.</p>}
          {!plan.day.can_trade && <p className="text-sm text-trade-yellow">{plan.day.text}</p>}
          {plan.warning && <p className="text-sm text-trade-yellow">{plan.warning}</p>}
          <table className="w-full text-sm">
            <thead><tr className="text-text-secondary text-xs text-left"><th className="font-medium py-1">Target</th><th className="font-medium text-right">Price</th><th className="font-medium text-right">Lots</th><th className="font-medium text-right">Profit</th></tr></thead>
            <tbody className="font-mono">
              {plan.targets.map((t) => (
                <tr key={t.r} className={`border-t border-trade-border ${t.lots ? '' : 'text-text-tertiary'}`}>
                  <td className="py-1.5">TP{t.r}</td><td className="text-right">{price(t.price)}</td>
                  <td className="text-right">{t.lots || '-'}</td><td className="text-right">{t.lots ? signed(t.profit) : '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {plan.not_split && <p className="text-xs text-text-secondary">This lot is too small to split fully, so more of it runs to the last target.</p>}
          {plan.goal_price !== null && plan.goal_r !== null && (
            <p className="text-sm text-trade-green">Your goal for today is reached at {price(plan.goal_price)} ({plan.goal_r}R) with the full lot.</p>
          )}
          <p className="text-xs text-text-secondary">On your phone, open one order per target with the lots above. The journal counts them as one trade.</p>
        </div>
      )}
    </Card>
  );
};

const RangeCard: React.FC<{ rows: NonNullable<Today['ranges']>; btc: Today['btc_trend']; onUse: (symbol: string, s: Setup) => void }> = ({ rows, btc, onUse }) => {
  const left = (s: number) => (s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m` : `${Math.ceil(s / 60)}m`);
  const say = (r: Range) => ({
    WAIT: 'Inside the range, nothing yet',
    NO_TRADE: 'Took both sides, no trade',
    SWEEPING: `Beyond the ${r.side === 'SELL' ? 'high' : 'low'} now, wait for a close back inside`,
    FORMING: `Possible ${r.side?.toLowerCase()} if it closes inside`,
  }[r.state]);
  return (
    <Card title="Candle Range setups" icon={Target}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm min-w-[34rem]">
          <thead><tr className="text-text-secondary text-xs text-left">
            <th className="font-medium py-1">Market</th><th className="font-medium">Range</th><th className="font-medium">Low to high</th>
            <th className="font-medium">Now</th><th className="font-medium text-right">Closes in</th></tr></thead>
          <tbody>
            {rows.map((row) => row.ranges.length === 0 ? (
              <tr key={row.symbol} className="border-t border-trade-border"><td className="py-2 text-text-primary">{nice(row.symbol)}</td>
                <td colSpan={4} className="text-text-secondary">{row.note}</td></tr>
            ) : row.ranges.map((r) => (
              <React.Fragment key={row.symbol + r.hours}>
                <tr className="border-t border-trade-border">
                  <td className="py-2 text-text-primary">{nice(row.symbol)}</td><td className="font-mono">{r.hours}h</td>
                  <td className="font-mono text-text-secondary whitespace-nowrap">{price(r.low)} to {price(r.high)}</td>
                  <td className={r.state === 'FORMING' ? (r.side === 'BUY' ? 'text-trade-green' : 'text-trade-red') : 'text-text-secondary'}>{say(r)}</td>
                  <td className="font-mono text-right text-text-secondary whitespace-nowrap">{left(r.closes_in)}</td>
                </tr>
                {r.setup && !r.setup.done && (
                  <tr><td colSpan={5} className="pb-3">
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg bg-trade-bg/60 px-3 py-2">
                      <span className={`font-bold ${r.setup.side === 'BUY' ? 'text-trade-green' : 'text-trade-red'}`}>{r.setup.side}</span>
                      <span className="font-mono text-xs">entry {price(r.setup.entry)}</span><span className="font-mono text-xs">stop {price(r.setup.sl)}</span>
                      <span className="font-mono text-xs">middle {price(r.setup.mid)}</span><span className="font-mono text-xs">target {price(r.setup.target)}</span>
                      <button className="text-trade-blue text-xs font-semibold ml-auto" onClick={() => onUse(row.symbol, r.setup!)}>Get lot size</button>
                    </div></td></tr>
                )}
              </React.Fragment>
            )))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-text-secondary mt-3">These bare rules had no edge in testing. Your order flow reading has to add it, so tag every trade in the journal.</p>
      {btc && <p className="text-xs text-text-secondary mt-1">Bitcoin background: the last daily close is {btc.above ? 'above' : 'below'} its 50-day average ({price(btc.average)}), so the long trend points {btc.above ? 'up' : 'down'}.</p>}
    </Card>
  );
};

const SettingsForm: React.FC<{ settings: Settings; onSaved: () => void }> = ({ settings, onSaved }) => {
  const [s, setS] = useState(settings);
  const field = (k: keyof Settings, label: string, step = 'any', max?: number) => (
    <label className="text-xs text-text-secondary">{label}
      <input className="input mt-1 font-mono" type="number" min="0" max={max} step={step} required value={String(s[k])}
        onChange={(e) => setS({ ...s, [k]: Number(e.target.value) })} />
    </label>
  );
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await desk.saveSettings(s);
      toast.success('Plan saved');
      onSaved();
    } catch (err) {
      toast.error(problem(err, 'Check the numbers: risk up to 5%, loss limit up to 20%'));
    }
  };
  return (
    <form onSubmit={save} className="glass p-5 grid grid-cols-2 lg:grid-cols-5 gap-3 items-end">
      {field('goal', `Daily goal (${s.goal_currency})`)}
      {field('risk_percent', 'Risk per trade (%)', 'any', 5)}
      {field('loss_percent', 'Daily loss limit (%)', 'any', 20)}
      {field('max_trades', 'Trades per day', '1', 20)}
      <button className="btn-primary">Save plan</button>
      <label className="col-span-2 lg:col-span-5 text-sm text-text-secondary flex items-center gap-2">
        <input type="checkbox" checked={s.range_alerts} onChange={(e) => setS({ ...s, range_alerts: e.target.checked })} />
        Send 4h Candle Range setups to Telegram
      </label>
    </form>
  );
};

const TodayTab: React.FC = () => {
  const [data, setData] = useState<Today | null>(null);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState(false);
  const [preset, setPreset] = useState<{ symbol: string; side: 'BUY' | 'SELL'; stop: number; key: number } | null>(null);
  const load = useCallback(async () => {
    try {
      setData((await desk.today()).data);
      setError('');
    } catch (err) {
      setError(problem(err, 'The Day Desk could not load. Is the backend running?'));
    }
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 20000);
    return () => clearInterval(t);
  }, [load]);

  if (!data) return <p className={error ? 'text-trade-red' : 'text-text-secondary'}>{error || 'Loading your day…'}</p>;
  const use = (symbol: string, s: Setup) => {
    setPreset({ symbol, side: s.side, stop: s.sl, key: Date.now() });
    document.getElementById('lot')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };
  return (
    <div className="space-y-5">
      {error && <p className="text-trade-red text-sm">{error}</p>}
      {data.connected && data.day && data.account ? <DayCard day={data.day} currency={data.account.currency} /> : (
        <section className="glass p-6 border-trade-red/40"><h2 className="text-lg font-bold">MT5 isn't connected</h2>
          <p className="text-text-secondary text-sm mt-1">{data.error}</p></section>
      )}
      <div className="flex items-center justify-between text-xs text-text-secondary">
        <span>{data.account ? `${data.account.trade_mode === 'DEMO' ? 'Demo' : data.account.trade_mode} account ${data.account.login}, balance ${data.account.currency} ${num(data.account.balance)}. Only trades you place by hand count.` : ''}</span>
        <button className="btn-ghost text-xs" onClick={() => setEditing(!editing)}><Settings2 className="w-3 h-3" />{editing ? 'Close' : 'Change plan'}</button>
      </div>
      {editing && <SettingsForm settings={data.settings} onSaved={() => { setEditing(false); load(); }} />}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
        <div className="lg:col-span-2 space-y-5 min-w-0">
          {data.ranges && <RangeCard rows={data.ranges} btc={data.btc_trend} onUse={use} />}
          <div className="grid sm:grid-cols-2 gap-5">
            <Card title="Sessions" icon={Clock}>
              <ul className="space-y-2 text-sm">
                {data.sessions.map((s) => (
                  <li key={s.name} className="flex justify-between gap-3">
                    <span className="flex items-center gap-2 text-text-primary"><span className={`status-dot ${s.open ? 'status-dot-green' : 'status-dot-yellow opacity-40'}`} />{s.name}</span>
                    <span className="text-text-secondary">{s.open ? `open until ${when(s.closes)}` : `opens ${when(s.opens)}`}</span>
                  </li>
                ))}
              </ul>
            </Card>
            <Card title="Big news, next 24 hours" icon={Newspaper}>
              {data.news.events.length ? (
                <ul className="space-y-2 text-sm">
                  {data.news.events.map((e) => (
                    <li key={e.time + e.title} className="flex justify-between gap-3"><span className="text-text-primary">{e.currency} {e.title}</span>
                      <span className="text-text-secondary whitespace-nowrap">{when(e.time)}</span></li>
                  ))}
                </ul>
              ) : <p className="text-sm text-text-secondary">{data.news.ok ? 'Nothing big for the dollar or the yen.' : "The news calendar couldn't be read. Check it yourself before trading."}</p>}
            </Card>
          </div>
        </div>
        <LotCard symbols={data.symbols} preset={preset} />
      </div>
    </div>
  );
};

// ------------------------------------------------------------------ journal

const GroupTable: React.FC<{ title: string; rows: Group[] }> = ({ title, rows }) => (
  <div className="glass p-5">
    <h3 className="text-sm font-bold text-text-primary mb-3">{title}</h3>
    {rows.length === 0 ? <p className="text-sm text-text-secondary">No trades yet.</p> : (
      <table className="w-full text-sm">
        <thead><tr className="text-text-secondary text-xs text-left"><th className="font-medium" /><th className="font-medium text-right">Trades</th><th className="font-medium text-right">Won</th><th className="font-medium text-right">Average</th></tr></thead>
        <tbody>{rows.map((g) => (
          <tr key={g.name} className="border-t border-trade-border"><td className="py-1.5 text-text-primary">{nice(g.name)}</td>
            <td className="text-right font-mono">{g.trades}</td><td className="text-right font-mono">{g.win}%</td>
            <td className={`text-right font-mono ${tone(g.avg_r)}`}>{g.avg_r === null ? '-' : `${signed(g.avg_r)}R`}</td></tr>
        ))}</tbody>
      </table>
    )}
  </div>
);

const JournalTab: React.FC = () => {
  const [data, setData] = useState<Journal | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    try {
      setData((await desk.journal()).data);
      setError('');
    } catch (err) {
      setError(problem(err, 'The journal could not load. Is the backend running?'));
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  const save = async (t: Trade, change: Partial<Pick<Trade, 'setup' | 'flow' | 'followed_plan' | 'note'>>) => {
    try {
      await desk.tag({ ids: t.ids, ...change });
      load();
    } catch (err) {
      toast.error(problem(err, 'Not saved'));
    }
  };
  if (!data) return <p className={error ? 'text-trade-red' : 'text-text-secondary'}>{error || 'Reading your trades from MT5…'}</p>;
  const s = data.stats;
  return (
    <div className="space-y-5">
      {error && <p className="text-sm text-trade-red">{error}</p>}
      {data.note && <p className="text-sm text-trade-yellow">{data.note}</p>}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[['Closed trades', String(s.closed), null], ['Result', signed(s.profit), s.profit], ['Won', s.win === null ? '-' : `${s.win}%`, null],
          ['Average per trade', s.avg_r === null ? '-' : `${signed(s.avg_r)}R`, s.avg_r]].map(([label, value, n]) => (
          <div key={label as string} className="glass p-4"><p className="text-xs text-text-secondary">{label}</p>
            <p className={`text-2xl font-bold font-mono mt-1 ${n === null ? 'text-text-primary' : tone(n as number)}`}>{value}</p></div>
        ))}
      </div>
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
              <tr key={t.ids[0]} className="border-t border-trade-border align-middle">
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
                <td><input aria-label="Note" className="input py-1 min-w-[10rem]" defaultValue={t.note ?? ''} placeholder="What did you see?"
                  onBlur={(e) => e.target.value !== (t.note ?? '') && save(t, { note: e.target.value })} /></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Card>
    </div>
  );
};

// ------------------------------------------------------------------ strategy lab

const VERDICT = { PASS: ['Passed', 'text-trade-green'], CLOSE: ['Close', 'text-trade-yellow'], FAIL: ['Failed', 'text-trade-red'] } as const;
const PAPER: Record<string, string> = { PAPER: 'on paper', PROVEN: 'proven on paper', RETIRED: 'retired' };

const FinderCard: React.FC<{ finder: Finder; job: Lab['job']; running: boolean; start: (job: () => Promise<unknown>) => Promise<boolean> }> = ({ finder, job, running, start }) => {
  const [text, setText] = useState('');
  const ready = finder.ai.length > 0;
  const read = async () => { if (await start(() => desk.readStrategy(text.trim()))) setText(''); };
  return (
    <Card title="Strategy finder" icon={Search} right={<button className="btn-primary text-sm" onClick={() => start(desk.findStrategies)} disabled={running}>{job === 'find' ? 'Searching…' : 'Find new strategies'}</button>}>
      <p className="text-sm text-text-secondary">Once a week it searches the web, turns what it reads into rules, tests them on your five markets and tries new combinations.</p>
      {ready
        ? <p className="text-sm text-text-secondary mt-2">Pages are read by {finder.ai.join(', then ')}.{finder.last && ` Last round: ${new Date(finder.last).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}.`}</p>
        : <p className="text-sm text-trade-yellow mt-2">It can't read pages yet. Add a free GEMINI_API_KEY or GROQ_API_KEY to Backend/engine/.env and restart TradeForge. Testing and combining work without it.</p>}
      <div className="mt-4 flex flex-col sm:flex-row gap-3 sm:items-start">
        <textarea className="input flex-1 min-h-[2.75rem]" rows={2} aria-label="Link or strategy text" value={text} onChange={(e) => setText(e.target.value)}
          placeholder="Paste a link, or the rules or transcript of a video" />
        <button className="btn-ghost shrink-0" onClick={read} disabled={running || !ready || text.trim().length < 10}>{job === 'read' ? 'Reading…' : 'Test this'}</button>
      </div>
      {finder.note && <p className="text-sm text-text-primary mt-4">{finder.note}</p>}
      {finder.log.length > 0 && (
        <details className="mt-3 text-sm"><summary className="cursor-pointer text-trade-blue font-semibold text-xs">What it read last</summary>
          <ul className="mt-2 divide-y divide-trade-border">{finder.log.map((x, i) => (
            <li key={x.at + i} className="py-2 min-w-0"><p className="text-text-primary break-words">{x.url.startsWith('https://') ? <a className="underline" href={x.url} target="_blank" rel="noreferrer">{x.title || x.url}</a> : x.title}</p>
              <p className="text-xs text-text-secondary break-words">{x.result}</p></li>
          ))}</ul>
        </details>
      )}
    </Card>
  );
};

const LabTab: React.FC = () => {
  const [data, setData] = useState<Lab | null>(null);
  const [error, setError] = useState('');
  const [all, setAll] = useState(false);
  const load = useCallback(async () => {
    try {
      setData((await desk.lab()).data);
      setError('');
    } catch (err) {
      setError(problem(err, 'The lab could not load. Is the backend running?'));
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!data?.running) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [data?.running, load]);
  const start = async (job: () => Promise<unknown>) => {
    try {
      await job();
      load();
      return true;
    } catch (err) {
      toast.error(problem(err, 'The lab did not start'));
      return false;
    }
  };
  if (!data) return <p className={error ? 'text-trade-red' : 'text-text-secondary'}>{error || 'Opening the lab…'}</p>;
  const count = (v: string) => data.tests.filter((t) => t.verdict === v).length;
  const first = (t: LabTest) => (t.recipe === 'candle_range' ? 0 : 1);           // main method on top, then by exam strength
  const rows = (all ? [...data.tests] : data.tests.filter((t) => t.verdict !== 'FAIL' || t.recipe === 'candle_range')).sort((a, b) => first(a) - first(b));
  const paper = [...data.frozen].sort((a, b) => (b.weight ?? 0) - (a.weight ?? 0));
  return (
    <div className="space-y-5">
      {error && <p className="text-sm text-trade-red">{error}</p>}
      <section className="glass p-5 sm:p-6 flex flex-col sm:flex-row justify-between gap-4">
        <div className="max-w-2xl">
          <h2 className="text-xl font-bold">{data.tests.length === 0 ? 'Nothing tested yet' : `${count('PASS')} passed, ${count('CLOSE')} came close, ${count('FAIL')} failed`}</h2>
          <p className="text-sm text-text-secondary mt-1">Settings are picked on the older 70% of the price history. The newest 30% is the exam, with HFM's costs. The more ideas are tried, the harder it is to pass: the mark is now t {data.pass_mark.toFixed(1)}. A pass still has to prove itself on paper.</p>
        </div>
        <div className="sm:text-right shrink-0">
          <button className="btn-ghost" onClick={() => start(desk.runLab)} disabled={data.running}>{data.job === 'test' ? 'Testing…' : 'Test again with new prices'}</button>
          <p className="text-xs text-text-secondary mt-2">{data.failed ? 'The last run stopped with an error. See the backend window.' : data.updated ? `Updated ${new Date(data.updated).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}` : ''}</p>
        </div>
      </section>
      <FinderCard finder={data.finder} job={data.job} running={data.running} start={start} />
      {paper.length > 0 && (
        <Card title="Being tested on paper" icon={CalendarClock}>
          <ul className="space-y-2 text-sm">{paper.map((f) => (
            <li key={f.recipe + f.symbol} className="flex flex-wrap justify-between gap-x-4">
              <span className="text-text-primary">{data.recipes[f.recipe]?.name ?? f.recipe}, {nice(f.symbol)}{f.from && <span className="text-text-secondary"> (from {f.from})</span>}</span>
              <span className="text-text-secondary">{PAPER[f.status] ?? f.status}: {f.forward.n} of 50 new trades{f.forward.n > 0 && `, ${signed(f.forward.avg)}R average`}{!!f.weight && <b className="text-trade-green">, weight {Math.round(f.weight * 100)}%</b>}</span>
            </li>
          ))}</ul>
          <p className="text-xs text-text-secondary mt-4">{paper.some((f) => f.weight) ? 'Weight shows how much each strategy has earned your trust. It shifts slowly, on new trades only.' : 'None has earned any weight yet. That takes at least 20 new trades and a profit.'}</p>
        </Card>
      )}
      <Card title="Results" icon={Beaker} right={<button className="text-xs text-trade-blue font-semibold" onClick={() => setAll(!all)}>{all ? 'Hide the failures' : `Show all ${data.tests.length}`}</button>}>
        <div className="overflow-x-auto"><table className="w-full text-sm min-w-[54rem]">
          <thead><tr className="text-text-secondary text-xs text-left"><th className="font-medium py-1 w-64">Idea</th><th className="font-medium">Market</th><th className="font-medium">Verdict</th>
            <th className="font-medium text-right">Exam average</th><th className="font-medium text-right">Exam trades</th><th className="font-medium text-right px-6">Won</th><th className="font-medium">What held it back</th></tr></thead>
          <tbody>{rows.map((t) => {
            const r = data.recipes[t.recipe];
            return (
              <tr key={t.recipe + t.symbol} className="border-t border-trade-border align-top">
                <td className="py-2.5 pr-4 max-w-[18rem]"><p className="text-text-primary">{r?.name ?? t.recipe}</p>
                  <p className="text-xs text-text-secondary break-words">{r && r.kind === 'mix' && 'Combination made by the lab'}{r?.kind === 'web' && r.url && 'Found online: '}{r?.url && r.kind !== 'mix' ? <a className="underline" href={r.url} target="_blank" rel="noreferrer">{r.source}</a> : r?.kind !== 'mix' && r?.source}</p></td>
                <td className="py-2.5 pr-3">{nice(t.symbol)}</td>
                <td className={`py-2.5 pr-3 font-semibold ${VERDICT[t.verdict][1]}`}>{VERDICT[t.verdict][0]}</td>
                <td className={`py-2.5 text-right font-mono ${tone(t.exam.n ? t.exam.avg : null)}`}>{t.exam.n ? `${signed(t.exam.avg)}R` : '-'}</td>
                <td className="py-2.5 text-right font-mono">{t.exam.n || '-'}</td><td className="py-2.5 text-right font-mono px-6">{t.exam.n ? `${Math.round(t.exam.win)}%` : '-'}</td>
                <td className="py-2.5 text-text-secondary text-xs">{t.why.join('; ') || 'Nothing'}
                  {t.older && `. Since ${t.older.from.slice(0, 4)}, before this history: ${signed(t.older.avg)}R over ${t.older.n} trades`}
                  {r && r.kind !== 'built_in' && <details className="mt-1"><summary className="cursor-pointer text-trade-blue font-semibold">Show the rules</summary><p className="mt-1">{r.about}
                    {r.missing.length > 0 && ` Not included: ${r.missing.join('; ')}.`}</p></details>}</td>
              </tr>
            );
          })}</tbody>
        </table></div>
      </Card>
    </div>
  );
};

// ------------------------------------------------------------------ page

const TITLES = { today: 'Day Desk', journal: 'Journal', lab: 'Strategy lab' } as const;

const Desk: React.FC<{ view?: keyof typeof TITLES }> = ({ view = 'today' }) => (
  <div className="space-y-6">
    <h1 className="text-2xl sm:text-3xl font-bold text-text-primary">{TITLES[view]}</h1>
    {view === 'today' && <TodayTab />}
    {view === 'journal' && <JournalTab />}
    {view === 'lab' && <LabTab />}
  </div>
);

export default Desk;
