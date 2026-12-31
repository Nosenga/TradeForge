import React, { useState } from 'react';
import toast from 'react-hot-toast';
import { Trophy } from 'lucide-react';
import { desk } from '../../api/client';
import { Num } from '../../components/life';
import { Card, num, problem, signed, tone, when } from './shared';
import type { Challenge, Day } from './shared';

const usd = (n: number) => `$${num(n)}`;
const MOOD = { OPEN: '', PASSED: '!border-trade-green/60', PAYOUT: '!border-trade-green/60', BROKEN: '!border-trade-red/60' };

const Meter: React.FC<{ name: string; part: number; color: string; left: string; note: string }> = ({ name, part, color, left, note }) => (
  <div className="min-w-0">
    <div className="flex justify-between gap-2 text-sm"><span className="text-text-secondary">{name}</span><span className="font-mono text-text-primary">{left}</span></div>
    <div className="h-2 rounded-full bg-trade-border mt-2 overflow-hidden" role="progressbar" aria-label={name} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(part * 100)}>
      <div className={`h-full rounded-full ${color}`} style={{ width: `${Math.min(1, Math.max(0, part)) * 100}%`, transition: 'width .8s cubic-bezier(.2,.8,.2,1)' }} /></div>
    <p className="text-xs text-text-secondary mt-1.5">{note}</p>
  </div>
);
const room = (part: number) => (part <= 0.25 ? 'bg-trade-red' : part <= 0.5 ? 'bg-trade-yellow' : 'bg-trade-green');

/** Practise a funded account on the demo, with the firm's rules. `floating` is the open result right now, in account money. */
export const ChallengeCard: React.FC<{ day: Day; floating: number; onChanged: () => void }> = ({ day, floating, onChanged }) => {
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const act = async (job: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try { await job(); toast.success(done); setAsking(false); } catch (err) { toast.error(problem(err, 'That did not work. Try again')); }
    setBusy(false);
    onChanged();
  };
  const stop = asking ? (
    <span className="flex flex-wrap items-center gap-2 text-xs text-text-secondary">Its attempts are forgotten. Your trades stay in the journal.
      <button className="text-trade-red font-semibold p-1" disabled={busy} onClick={() => act(desk.stopChallenge, 'Challenge stopped')}>Stop it</button>
      <button className="text-text-primary font-semibold p-1" onClick={() => setAsking(false)}>Keep it</button></span>
  ) : <button className="text-xs text-text-secondary hover:text-text-primary p-1" onClick={() => setAsking(true)}>Stop the challenge</button>;

  if (day.challenge_note) return <Card title="Funded account practice" icon={Trophy} right={stop}><p className="text-sm text-trade-yellow">{day.challenge_note}</p></Card>;
  const c: Challenge | null = day.challenge;
  if (!c) return (
    <Card title="Funded account practice" icon={Trophy}>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="text-sm text-text-secondary max-w-2xl">Follow the rules of The5ers' $2,500 challenge on your demo before you pay for one: make 10%, then 5%, without losing 5% in a day or 10% in total. While it runs, your lots, daily limit and goal are worked out for $2,500.</p>
        <button className="btn-primary" disabled={busy} onClick={() => act(desk.startChallenge, 'Phase 1 has started')}>{busy ? 'Starting…' : 'Start phase 1'}</button>
      </div>
    </Card>
  );
  // The open result moves with the price between two full updates.
  const rate = c.balance > 0 ? day.balance / c.balance : 1;
  const moved = c.status === 'OPEN' && c.open > 0 && rate > 0 ? (floating - day.floating) / rate : 0;
  const today = Math.max(0, c.day.room + moved), total = Math.max(0, c.total.room + moved), result = c.equity + moved - c.size;
  const failed = c.history.filter((h) => h.result === 'Broken').length + (c.status === 'BROKEN' ? 1 : 0);
  return (
    <Card title={`${c.phase_name} of ${c.firm}`} icon={Trophy} right={stop} className={MOOD[c.status]}>
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 mb-5">
        <div className="min-w-0"><p className={`font-semibold ${c.status === 'BROKEN' ? 'text-trade-red' : c.status === 'OPEN' ? 'text-text-primary' : 'text-trade-green'}`}>
          {{ OPEN: 'Running', PASSED: `${c.phase_name} passed`, PAYOUT: 'Payout possible', BROKEN: 'Challenge over' }[c.status]}</p>
          <p className="text-sm text-text-secondary mt-0.5">{c.text}</p></div>
        <div className="text-right"><p className="text-2xl font-bold font-mono text-text-primary"><Num value={c.equity + moved} show={usd} flash /></p>
          <p className={`text-sm font-mono ${tone(result)}`}>{signed(result)} since {new Date(c.started).toLocaleDateString([], { day: 'numeric', month: 'short' })}</p></div>
      </div>
      <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-x-6 gap-y-5">
        {c.target ? <Meter name="Target" part={c.profit / c.target} color="bg-gradient-primary" left={`${usd(Math.max(0, c.profit))} of ${usd(c.target)}`} note={`${c.target_percent}% profit from closed trades`} />
          : <Meter name="Your share" part={c.payout ? 1 : 0} color="bg-gradient-primary" left={usd(c.payout ?? 0)} note="80% of the profit, every 14 days" />}
        <Meter name="Can lose today" part={today / c.day.limit} color={room(today / c.day.limit)} left={usd(today)} note={`Their 5% limit, new day at ${when(c.day.ends)}`} />
        <Meter name="Can lose in total" part={total / c.total.limit} color={room(total / c.total.limit)} left={usd(total)} note={`Never below ${usd(c.total.floor)}`} />
        <Meter name="Good days" part={c.good_days / c.good_days_needed} color="bg-gradient-primary" left={`${c.good_days} of ${c.good_days_needed}`} note={`A day with ${usd(c.good_day)} profit or more`} />
      </div>
      {c.status !== 'OPEN' && (
        <button className="btn-primary mt-5" disabled={busy} onClick={() => (c.status === 'BROKEN' ? act(desk.startChallenge, 'Phase 1 has started again') : act(desk.nextPhase, 'The next phase has started'))}>
          {c.status === 'BROKEN' ? 'Start again in phase 1' : c.phase === 1 ? 'Start phase 2' : c.phase === 2 ? 'Go on as funded' : 'Take the payout and go on'}</button>
      )}
      {failed > 0 && <p className="text-sm text-trade-yellow mt-4">{failed} failed attempt{failed > 1 ? 's' : ''} so far. For real that would have cost you about ${failed * c.fee} in fees.</p>}
      <p className="text-xs text-text-secondary mt-4">Counts every trade you place by hand after the start, so use the lots from this page. Open no trade from 2 minutes before to 2 minutes after big news. Rules as published on 31 December 2026: check the5ers.com before you pay.</p>
    </Card>
  );
};
