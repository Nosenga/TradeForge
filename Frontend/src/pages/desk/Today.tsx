import React, { useCallback, useEffect, useRef, useState } from 'react';
import toast from 'react-hot-toast';
import { BellRing, Clock, Crosshair, Newspaper, Settings2, Target } from 'lucide-react';
import { desk, kept } from '../../api/client';
import { Grow, Loading, Num, Ring, burst, countdown, every, useNow } from '../../components/life';
import { ChallengeCard } from './Challenge';
import { LearnedToday } from './Learned';
import { FlowCard, FlowLine } from './Flow';
import { Card, away, nice, num, price, problem, quote, signed, tone, when } from './shared';
import type { Alerts, Day, LotPlan, Range, Settings, Setup, Today } from './shared';

type Prices = Record<string, number>;

const HEAD: Record<Day['status'], string> = {
  OK: 'You can trade', GOAL: 'Goal reached', GOAL_OPEN: 'Goal in reach', LIMIT: 'Stop for today', MAX_TRADES: 'No new trades today',
};
const MOOD: Record<Day['status'], string> = { OK: '#3b82f6', GOAL: '#00e676', GOAL_OPEN: '#00e676', LIMIT: '#ff3d57', MAX_TRADES: '#fbbf24' };

const DayCard: React.FC<{ day: Day; currency: string; most: number; floating: number }> = ({ day, currency, most, floating }) => {
  // One line from the loss limit (left) to the goal (right), with today's result on it. The open result moves with the price.
  const total = day.banked + floating;
  const goal = day.goal || day.limit;
  const at = Math.min(100, Math.max(0, ((total + day.limit) / (goal + day.limit || 1)) * 100));
  const zero = (day.limit / (goal + day.limit || 1)) * 100;
  const losing = total < 0;
  const part = Math.max(0, losing ? -total / (day.limit || 1) : total / goal);
  const ring = useRef<HTMLDivElement>(null);
  const before = useRef<Day['status'] | null>(null);
  useEffect(() => {
    if (before.current && before.current !== 'GOAL' && day.status === 'GOAL') burst(ring.current);
    before.current = day.status;
  }, [day.status]);
  return (
    <section className="glass tf-hero p-5 sm:p-7" data-mood={day.status} aria-live="polite"
      style={{ '--mood': MOOD[day.status], borderColor: `${MOOD[day.status]}66` } as React.CSSProperties}>
      <div className="grid grid-cols-[auto_1fr] sm:flex items-center gap-5 sm:gap-7">
        <div ref={ring}>
          <Ring part={part} size={124} width={9} color={losing ? '#ff3d57' : part >= 1 ? '#00e676' : undefined}>
            <span className="text-center"><span className="block text-2xl font-bold font-mono text-text-primary"><Num value={Math.round(part * 100)} show={(n) => `${Math.round(n)}%`} /></span>
              <span className="block text-[.7rem] text-text-secondary">{losing || !day.goal ? 'of the limit' : 'of the goal'}</span></span>
          </Ring>
        </div>
        <div className="order-last sm:order-none col-span-2 flex-1 min-w-0">
          <h2 className="text-2xl font-bold text-text-primary">{HEAD[day.status]}</h2>
          <p className="text-text-secondary text-sm mt-1">{day.text}</p>
          <div className="flex items-center gap-2 mt-3" title={`${day.taken} of ${most} trades taken`}>
            {Array.from({ length: Math.min(12, Math.max(most, day.taken)) }, (_, i) => (
              <span key={i} className={`h-2 w-7 rounded-full transition-colors ${i >= day.taken ? 'bg-trade-border' : i < most ? 'bg-gradient-primary' : 'bg-trade-red'}`} />
            ))}
            <span className="text-xs text-text-secondary ml-1">{day.taken} of {most} trades</span>
          </div>
        </div>
        <div className="text-right">
          <p className={`text-3xl sm:text-4xl font-bold font-mono ${tone(total)}`}><Num value={total} show={signed} flash /></p>
          <p className="text-text-secondary text-xs mt-1">{currency} today{day.open > 0 && `, ${signed(floating)} still open`}</p>
        </div>
      </div>
      <div className="relative h-2 rounded-full bg-trade-border mt-7">
        <div className={`absolute h-2 rounded-full ${losing ? 'bg-trade-red' : 'bg-trade-green'}`}
          style={{ left: `${Math.min(at, zero)}%`, width: `${Math.abs(at - zero)}%`, transition: 'all .8s cubic-bezier(.2,.8,.2,1)' }} />
        <div className="absolute -top-1 h-4 w-px bg-text-secondary" style={{ left: `${zero}%` }} />
        <div className="tf-price" style={{ left: `${at}%` }} />
      </div>
      <div className="flex justify-between text-xs text-text-secondary mt-3 font-mono">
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

/** Stop, entry and the three targets on one line, drawn to scale. */
const Ladder: React.FC<{ plan: LotPlan }> = ({ plan }) => {
  const at = (r: number) => ((r + 1) / 4) * 100;
  return (
    <div className="pt-1 pb-6 px-3" aria-hidden="true">
      <div className="relative h-1.5 rounded-full bg-trade-border">
        <div className="absolute h-1.5 rounded-l-full bg-trade-red/70" style={{ left: 0, width: '25%' }} />
        <div className="absolute h-1.5 rounded-r-full bg-trade-green/60" style={{ left: '25%', width: '75%' }} />
        {[{ r: -1, name: 'Stop' }, { r: 0, name: 'Entry' }, ...plan.targets.map((t) => ({ r: t.r, name: `TP${t.r}` }))].map(({ r, name }) => (
          <React.Fragment key={name}>
            <span className={`absolute -top-1 w-3.5 h-3.5 -ml-[7px] rounded-full border-2 border-trade-card ${r < 0 ? 'bg-trade-red' : r === 0 ? 'bg-text-primary' : 'bg-trade-green'}`} style={{ left: `${at(r)}%` }} />
            <span className="absolute top-4 -translate-x-1/2 text-[.7rem] text-text-secondary" style={{ left: `${at(r)}%` }}>{name}</span>
          </React.Fragment>
        ))}
        {plan.goal_r !== null && plan.goal_r > 0 && plan.goal_r <= 3 && <span className="absolute -top-2 h-[1.4rem] w-0.5 bg-trade-yellow" style={{ left: `${at(plan.goal_r)}%` }} title="Your goal" />}
      </div>
    </div>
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
        <div className="mt-5 space-y-3 tf-in">
          <div className="flex items-end justify-between">
            <p className="text-3xl font-bold font-mono text-text-primary"><Num value={plan.lots} show={(n) => String(+n.toFixed(2))} /> <span className="text-sm font-sans text-text-secondary">lots</span></p>
            <p className="text-sm text-text-secondary text-right">Loses {plan.currency} {num(plan.loss)} at the stop<br />({plan.percent}% of {plan.day.challenge ? 'the challenge' : 'your balance'})</p>
          </div>
          {plan.too_big && <p className="text-sm text-trade-red">Skip this one or use a closer stop: even the smallest lot risks more than your plan.</p>}
          {plan.news_block && <p className="text-sm text-trade-red">Not now: {plan.news_block}. The challenge forbids new trades until 2 minutes after it.</p>}
          {plan.over_limit && <p className="text-sm text-trade-red">This could take you past {plan.day.challenge ? 'a loss limit' : "today's loss limit"}.</p>}
          {!plan.day.can_trade && <p className="text-sm text-trade-yellow">{plan.day.text}</p>}
          {plan.learned?.loses.map((x) => <p key={x} className="text-sm text-trade-red">You lose on these. {x}.</p>)}
          {plan.learned?.halved && <p className="text-sm text-text-secondary">So TradeForge halved the lot. You can switch that off under Change plan.</p>}
          {plan.learned?.works.map((x) => <p key={x} className="text-sm text-trade-green">Works for you. {x}.</p>)}
          {plan.warning && <p className="text-sm text-trade-yellow">{plan.warning}</p>}
          <Ladder plan={plan} />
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

/** Last candle's low, middle and high, and where the price is now. Outside the lines is a sweep. */
const RangeBar: React.FC<{ r: Range; now: number }> = ({ r, now }) => {
  const size = r.high - r.low || 1, from = r.low - size * 0.3, at = (v: number) => Math.min(99, Math.max(1, ((v - from) / (size * 1.6)) * 100));
  const above = now > r.high, below = now < r.low;
  return (
    <div className="relative h-8" role="img" aria-label={`Price ${price(now)}, range ${price(r.low)} to ${price(r.high)}`}>
      <div className={`absolute inset-y-2 left-0 rounded-l-md bg-trade-green/10 ${below ? 'tf-swept !bg-trade-green/40' : ''}`} style={{ width: `${at(r.low)}%` }} />
      <div className="absolute inset-y-1 rounded bg-trade-blue/20 border-x-2 border-trade-blue/70" style={{ left: `${at(r.low)}%`, right: `${100 - at(r.high)}%` }} />
      <div className={`absolute inset-y-2 right-0 rounded-r-md bg-trade-red/10 ${above ? 'tf-swept !bg-trade-red/40' : ''}`} style={{ width: `${100 - at(r.high)}%` }} />
      <div className="absolute inset-y-1 border-l border-dashed border-text-tertiary" style={{ left: `${at((r.low + r.high) / 2)}%` }} />
      <div className="tf-price" style={{ left: `${at(now)}%` }} />
    </div>
  );
};

const RangeCard: React.FC<{ rows: NonNullable<Today['ranges']>; prices: Prices; read: number; btc: Today['btc_trend']; onUse: (symbol: string, s: Setup) => void; onFlow: (symbol: string) => void }> = ({ rows, prices, read, btc, onUse, onFlow }) => {
  const now = useNow();
  const say = (r: Range) => ({
    WAIT: 'Inside the range, nothing yet',
    NO_TRADE: 'Took both sides, no trade',
    SWEEPING: `Beyond the ${r.side === 'SELL' ? 'high' : 'low'}, wait for a close back inside`,
    FORMING: `Possible ${r.side?.toLowerCase()} if it closes inside`,
  }[r.state]);
  return (
    <Card title="Candle Range setups" icon={Target}>
      <div className="divide-y divide-trade-border -my-1">
        {rows.map((row) => {
          const p = prices[row.symbol] ?? row.ranges[0]?.price;
          return (
            <div key={row.symbol} className="py-4 grid md:grid-cols-[8.5rem_1fr] gap-x-5 gap-y-3">
              <div className="flex md:block items-baseline justify-between">
                <p className="font-bold text-text-primary">{nice(row.symbol)}</p>
                {p !== undefined && <p className="font-mono text-text-primary md:mt-1"><Num value={p} show={(n) => quote(row.symbol, n)} flash /></p>}
                {row.symbol === 'BTCUSD' && btc && <p className="text-xs text-text-secondary md:mt-1">Long trend {btc.above ? 'up' : 'down'}</p>}
              </div>
              {row.ranges.length === 0 ? <p className="text-sm text-text-secondary self-center">{row.note}</p> : (
                <div className="space-y-4 min-w-0">
                  {row.ranges.map((r) => {
                    const left = Math.max(0, r.closes_in - (now - read) / 1000);
                    return (
                      <div key={r.hours} className="min-w-0">
                        <div className="flex items-center justify-between gap-3 text-xs">
                          <span className="min-w-0"><b className="font-mono text-text-primary mr-2">{r.hours}h</b>
                            <span className={r.state === 'FORMING' ? `font-semibold ${r.side === 'BUY' ? 'text-trade-green' : 'text-trade-red'}` : r.state === 'SWEEPING' ? 'text-trade-yellow' : 'text-text-secondary'}>{say(r)}</span></span>
                          <span className="flex items-center gap-2 font-mono text-text-secondary shrink-0" title={`The ${r.hours}h candle closes in ${countdown(left)}`}>
                            <Ring part={1 - left / (r.hours * 3600)} size={16} width={2.5} color={left < 300 ? '#fbbf24' : undefined} /><span className={left < 300 ? 'text-trade-yellow' : ''}>{countdown(left)}</span></span>
                        </div>
                        <RangeBar r={r} now={p ?? r.price} />
                        <div className="flex justify-between text-[.7rem] font-mono text-text-secondary"><span>Low {quote(row.symbol, r.low)}</span><span>High {quote(row.symbol, r.high)}</span></div>
                        {r.side && <FlowLine flow={r.flow} side={r.side} onOpen={() => onFlow(row.symbol)} />}
                        {r.setup && !r.setup.done && (<>
                          <div className={`mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border px-3 py-2.5 ${r.setup.side === 'BUY' ? 'border-trade-green/40 bg-trade-green/5' : 'border-trade-red/40 bg-trade-red/5'}`}>
                            <span className={r.setup.side === 'BUY' ? 'badge-green' : 'badge-red'}>{r.setup.side}</span>
                            {([['Entry', r.setup.entry], ['Stop', r.setup.sl], ['Middle', r.setup.mid], ['Target', r.setup.target]] as const).map(([k, v]) => (
                              <span key={k} className="text-xs text-text-secondary">{k} <span className="font-mono text-text-primary">{quote(row.symbol, v)}</span></span>
                            ))}
                            <button className="btn-ghost !min-h-0 !py-1.5 !px-3 text-xs ml-auto" onClick={() => onUse(row.symbol, r.setup!)}>Get lot size</button>
                          </div>
                          <FlowLine flow={r.setup.flow} side={r.setup.side} onOpen={() => onFlow(row.symbol)} /></>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <p className="text-xs text-text-secondary mt-4 pt-4 border-t border-trade-border">Each bar is the last closed candle. The dashed line is its middle, the dot is the price now. These bare rules had no edge in testing, so your own reading has to add it. Tag every trade in the journal.</p>
      {btc && <p className="text-xs text-text-secondary mt-1">Bitcoin background: the last daily close is {btc.above ? 'above' : 'below'} its 50-day average ({price(btc.average)}), so the long trend points {btc.above ? 'up' : 'down'}.</p>}
    </Card>
  );
};

const Sessions: React.FC<{ rows: Today['sessions'] }> = ({ rows }) => {
  const now = useNow(15000);
  return (
    <Card title="Sessions" icon={Clock}>
      <ul className="space-y-4 text-sm">
        {rows.map((s) => {
          const a = Date.parse(s.opens), b = Date.parse(s.closes), open = now >= a && now < b;
          return (
            <li key={s.name}>
              <div className="flex justify-between gap-3 mb-2">
                <span className="flex items-center gap-2.5 text-text-primary">{open ? <span className="tf-ping text-trade-green" /> : <span className="w-2 h-2 rounded-full bg-text-tertiary/50" />}{s.name}</span>
                <span className="text-text-secondary">{open ? `open, ${away((b - now) / 1000)} left` : `opens ${when(s.opens)}`}</span>
              </div>
              <Grow part={open ? (now - a) / (b - a) : 0} />
            </li>
          );
        })}
      </ul>
    </Card>
  );
};

const News: React.FC<{ news: Today['news'] }> = ({ news }) => {
  const now = useNow(15000);
  return (
    <Card title="Big news, next 24 hours" icon={Newspaper}>
      {news.events.length ? (
        <ul className="space-y-2.5 text-sm">
          {news.events.map((e) => {
            const left = (Date.parse(e.time) - now) / 1000;
            return (
              <li key={e.time + e.title} className="flex justify-between gap-3"><span className="text-text-primary min-w-0"><b className="font-mono text-xs text-text-secondary mr-2">{e.currency}</b>{e.title}</span>
                <span className={`whitespace-nowrap text-right ${left < 1800 ? 'text-trade-yellow font-semibold' : 'text-text-secondary'}`} title={when(e.time)}>{left > 0 ? `in ${away(left)}` : 'now'}</span></li>
            );
          })}
        </ul>
      ) : <p className="text-sm text-text-secondary">{news.ok ? 'Nothing big for the dollar or the yen.' : "The news calendar couldn't be read. Check it yourself before trading."}</p>}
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
      <label className="col-span-2 lg:col-span-5 text-sm text-text-secondary flex items-center gap-2">
        <input type="checkbox" checked={s.flow_alerts} onChange={(e) => setS({ ...s, flow_alerts: e.target.checked })} />
        <span>Send order flow marks at a Candle Range high or low (unproven)</span>
      </label>
      <label className="col-span-2 lg:col-span-5 text-sm text-text-secondary flex items-center gap-2">
        <input type="checkbox" checked={s.range_alerts_1h} onChange={(e) => setS({ ...s, range_alerts_1h: e.target.checked })} />
        <span>Use 1h ranges too (about 8 a day; they lost twice as much as the 4h ones in tests)</span>
      </label>
      <label className="col-span-2 lg:col-span-5 text-sm text-text-secondary flex items-center gap-2">
        <input type="checkbox" checked={s.learn_acts} onChange={(e) => setS({ ...s, learn_acts: e.target.checked })} />
        <span>Halve the lot size for trades your own results say you lose on. It never makes a lot bigger.</span>
      </label>
    </form>
  );
};

const AlertsCard: React.FC<{ alerts: Alerts; settings: Settings; dayDone: boolean; onTested: () => void }> = ({ alerts, settings, dayDone, onTested }) => {
  const [busy, setBusy] = useState(false);
  const test = async () => {
    setBusy(true);
    try { await desk.testAlert(); toast.success('Sent. Check Telegram'); } catch (err) { toast.error(problem(err, 'The test could not be sent')); }
    setBusy(false);
    onTested();
  };
  const sends = [settings.range_alerts && '4h', settings.range_alerts_1h && '1h'].filter(Boolean).join(' and ');
  return (
    <Card title="Telegram alerts" icon={BellRing} right={<button onClick={test} disabled={busy} className="text-xs text-trade-blue font-semibold disabled:opacity-50">{busy ? 'Sending…' : 'Send a test'}</button>}>
      {!alerts.on ? <p className="text-sm text-trade-yellow">Off. TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing in Backend/engine/.env.</p>
        : alerts.error ? <p className="text-sm text-trade-red">Telegram didn't take the last message: {alerts.error}</p>
        : dayDone ? <p className="text-sm text-trade-yellow">Paused until tomorrow, because your trading day is finished.</p>
        : <p className="text-sm text-text-secondary">{sends ? `Sends new ${sends} Candle Range setups` : 'Setups are switched off'}{settings.flow_alerts ? ' and order flow marks at the edge of a range' : ''}. TradeForge and MT5 have to be open.</p>}
      {alerts.log.length > 0 && <ul className="mt-3 divide-y divide-trade-border text-sm">{alerts.log.map((x) => (
        <li key={x.at + x.title} className="py-2"><span className="flex justify-between gap-3"><span className="text-text-primary min-w-0">{x.title.replace(/^[A-Z0-9]+(?= \d+h)/, nice)}</span><span className="text-xs text-text-secondary whitespace-nowrap">{when(x.at)}</span></span>
          <span className={`text-xs ${x.result.startsWith('sent') ? 'text-trade-green' : x.result.startsWith('not delivered') ? 'text-trade-red' : 'text-text-secondary'}`}>{x.result.charAt(0).toUpperCase() + x.result.slice(1)}</span></li>
      ))}</ul>}
    </Card>
  );
};

const TodayTab: React.FC = () => {
  const [data, setData] = useState<{ today: Today; read: number } | null>(() => kept.get('today') ?? null);
  const [live, setLive] = useState<{ prices: Prices; floating: number; open: number } | null>(null);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState(false);
  const [preset, setPreset] = useState<{ symbol: string; side: 'BUY' | 'SELL'; stop: number; key: number } | null>(null);
  const [flowOf, setFlowOf] = useState('');
  const load = useCallback(async () => {
    try {
      const today = (await desk.today()).data;
      const fresh = { today, read: Date.now() };
      kept.set('today', fresh);
      setData(fresh);
      setError('');
    } catch (err) {
      setError(problem(err, 'The Day Desk could not load. Is the backend running?'));
    }
  }, []);
  useEffect(() => every(load, 20000), [load]);
  // Prices and the open result every 3 seconds, only while you look at the page.
  const connected = !!data?.today.connected;
  useEffect(() => {
    if (!connected) { setLive(null); return; }
    return every(async (wanted) => {
      try { const res = await desk.live(); if (wanted()) setLive(res.data); } catch { if (wanted()) setLive(null); }
    }, 3000);
  }, [connected]);
  // A trade was opened or closed: read the whole day again instead of waiting.
  const opened = useRef<number | null>(null);
  useEffect(() => {
    if (!live) return;
    if (opened.current !== null && opened.current !== live.open) load();
    opened.current = live.open;
  }, [live, load]);

  if (!data) return error ? <p className="text-trade-red">{error}</p> : <Loading />;
  const d = data.today;
  const use = (symbol: string, s: Setup) => {
    setPreset({ symbol, side: s.side, stop: s.sl, key: Date.now() });
    document.getElementById('lot')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };
  const openFlow = (symbol: string) => {
    setFlowOf(symbol);
    document.getElementById('flow')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  const flowSymbol = flowOf || d.symbols[0];
  return (
    <div className="space-y-5 tf-in">
      {error && <p className="text-trade-red text-sm">{error}</p>}
      {d.connected && d.day && d.account ? <DayCard day={d.day} currency={d.account.currency} most={d.settings.max_trades} floating={live && live.open === d.day.counted_open ? live.floating : d.day.floating} /> : (
        <section className="glass p-6 border-trade-red/40"><h2 className="text-lg font-bold">MT5 isn't connected</h2>
          <p className="text-text-secondary text-sm mt-1">{d.error}</p></section>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-text-secondary">
        {d.account ? <span className="flex items-center gap-2.5"><span className={live ? 'tf-ping text-trade-green shrink-0' : 'w-2 h-2 rounded-full bg-trade-yellow shrink-0'} title={live ? 'Live prices from MT5' : 'Waiting for live prices'} />
          <span>{d.account.trade_mode === 'DEMO' ? 'Demo' : d.account.trade_mode} account {d.account.login}, balance {d.account.currency} {num(d.account.balance)}. Only trades you place by hand count.</span></span> : <span />}
        <button className="btn-ghost text-xs" onClick={() => setEditing(!editing)}><Settings2 className="w-3 h-3" />{editing ? 'Close' : 'Change plan'}</button>
      </div>
      {d.connected && d.day && <ChallengeCard day={d.day} floating={live && live.open === d.day.counted_open ? live.floating : d.day.floating} onChanged={load} />}
      {editing && <SettingsForm settings={d.settings} onSaved={() => { setEditing(false); load(); }} />}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
        <div className="lg:col-span-2 min-w-0 space-y-5">{d.ranges ? <><RangeCard rows={d.ranges} prices={live?.prices ?? {}} read={data.read} btc={d.btc_trend} onUse={use} onFlow={openFlow} />
          <FlowCard symbols={d.symbols} symbol={flowSymbol} onSymbol={setFlowOf} ranges={d.ranges.find((r) => r.symbol === flowSymbol)?.ranges ?? []} /></> : <Sessions rows={d.sessions} />}</div>
        <div className="space-y-5 min-w-0">
          <LotCard symbols={d.symbols} preset={preset} />
          {d.learned && <LearnedToday learned={d.learned} acts={d.settings.learn_acts} />}
          {d.ranges && <Sessions rows={d.sessions} />}
          {d.alerts && <AlertsCard alerts={d.alerts} settings={d.settings} dayDone={!!d.day && !d.day.can_trade} onTested={load} />}
          <News news={d.news} />
        </div>
      </div>
    </div>
  );
};

export default TodayTab;
