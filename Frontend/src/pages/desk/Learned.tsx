import React, { useEffect, useState } from 'react';
import { Brain, X } from 'lucide-react';
import { Link } from 'react-router-dom';
import { desk } from '../../api/client';
import { Grow } from '../../components/life';
import { Card, problem, signed, tone } from './shared';
import type { Learned, Lesson } from './shared';

// The same habits as HABITS in Backend/engine/src/learned.py.
export const HABITS: Record<string, string> = {
  'closed-early': 'Closed too early', 'chased': 'Chased the price', 'entered-early': 'Got in too early', 'moved-stop': 'Moved the stop', 'revenge': 'Revenge trade',
  'news': 'Traded around news', 'waited': 'Waited for confirmation', 'with-trend': 'With the trend', 'against-trend': 'Against the trend', 'key-level': 'At a key level',
  'structure-break': 'Structure break', 'moving-average': 'Used a moving average',
};
const tagged = (note: string) => Object.fromEntries([...note.toLowerCase().matchAll(/#([a-z0-9][a-z0-9_-]*)/g)].map((m) => m[1]).filter((k) => !k.startsWith('no-'))
  .map((k) => [k, HABITS[k] ?? k.replace(/[-_]/g, ' ')]));
const without = (note: string, tag: string) => note.replace(new RegExp(`\\s*#${tag}(?![\\w-])`, 'gi'), '').trim();

/** The note, the habits in it, and a list to add one. A habit is a #hashtag in the note. `read` is what TradeForge read in the words. */
export const NoteCell: React.FC<{ note: string; max: number; read?: Record<string, string>; onSave: (note: string) => void }> = ({ note, max, read, onSave }) => {
  const has = { ...tagged(note), ...read };
  const add = (k: string) => { const next = `${without(note, `no-${k}`)} #${k}`.trim(); if (next.length <= max) onSave(next); };
  const drop = (k: string) => { const plain = without(note, k); onSave(tagged(note)[k] ? plain : `${plain} #no-${k}`.trim()); };
  return (
    <div className="py-2 min-w-[14rem]">
      <div className="flex gap-2">
        <input key={note} aria-label="Note" className="input py-1 min-w-[9rem]" maxLength={max} defaultValue={note} placeholder="What did you see?" onBlur={(e) => e.target.value !== note && onSave(e.target.value)} />
        <select aria-label="Add a habit" className="input py-1 !w-28 shrink-0" value="" onChange={(e) => e.target.value && add(e.target.value)}>
          <option value="">+ Habit</option>{Object.entries(HABITS).filter(([k]) => !has[k]).map(([k, name]) => <option key={k} value={k}>{name}</option>)}</select>
      </div>
      {Object.keys(has).length > 0 && <div className="flex flex-wrap gap-1.5 mt-1.5">{Object.entries(has).map(([k, name]) => (
        <span key={k} className="inline-flex items-center gap-1 rounded-full bg-trade-blue/10 text-trade-blue text-xs pl-2.5 pr-1 py-0.5">{name}
          <button type="button" aria-label={`Remove ${name}`} title="Not true? Remove it" className="p-0.5 rounded-full hover:bg-trade-blue/20" onClick={() => drop(k)}><X className="w-3 h-3" /></button></span>))}</div>}
    </div>
  );
};

const from = (l: Lesson) => [l.mt5 && `${l.mt5} MT5`, l.replay && `${l.replay} replay`].filter(Boolean).join(', ');

const Row: React.FC<{ l: Lesson; acts: boolean }> = ({ l, acts }) => {
  const sure = l.status !== 'watching', bad = l.status === 'loses';
  return (
    <li className="py-3 grid grid-cols-[1fr_auto] gap-x-4">
      <div className="min-w-0"><p className="text-sm font-semibold text-text-primary">{l.name}</p>
        <p className="text-xs text-text-secondary mt-0.5">{from(l)}, {l.win}% won</p>
        <p className={`text-xs mt-1 ${bad ? 'text-trade-red' : sure ? 'text-trade-green' : 'text-text-secondary'}`}>
          {bad ? (!l.fact ? 'Costs you money. You get a reminder.' : acts ? 'Costs you money. Its lot size is halved.' : 'Costs you money. Lot size left alone, as you chose.')
            : sure ? 'Works for you.' : l.why && `${l.why.charAt(0).toUpperCase()}${l.why.slice(1)}.`}</p>
        {!sure && l.needs !== null && l.needs <= 200 && <span className="block mt-2 max-w-xs"><Grow part={l.trades / (l.trades + l.needs)} className="bg-trade-blue" /></span>}</div>
      <p className={`font-mono text-sm text-right ${sure ? tone(l.avg_r) : 'text-text-secondary'}`}>{signed(l.avg_r)}R<span className="block text-xs font-sans text-text-secondary">a trade</span></p>
    </li>
  );
};

/** Everything TradeForge learned from the journal and the replays. `changed` is anything new when a trade or note was saved. */
export const LearnedCard: React.FC<{ changed: unknown }> = ({ changed }) => {
  const [v, setV] = useState<(Learned & { acts: boolean }) | null>(null);
  const [error, setError] = useState('');
  const [all, setAll] = useState(false);
  useEffect(() => {
    let here = true;
    desk.learned().then((r) => { if (here) { setV(r.data); setError(''); } }).catch((e) => { if (here) setError(problem(e, 'The lessons could not load.')); });
    return () => { here = false; };
  }, [changed]);
  if (!v) return error ? <p className="text-sm text-trade-red">{error}</p> : null;
  const sure = v.lessons.filter((l) => l.status !== 'watching'), rest = v.lessons.filter((l) => l.status === 'watching');
  const n = v.counted.mt5 + v.counted.replay, words = v.lessons.some((l) => !l.fact);
  return (
    <Card title="What TradeForge learned from you" icon={Brain} right={<span className="text-xs text-text-secondary text-right">{v.counted.mt5} MT5 and {v.counted.replay} replay trades</span>}>
      {sure.length > 0 ? <ul className="divide-y divide-trade-border -mt-2">{sure.map((l) => <Row key={l.key} l={l} acts={v.acts} />)}</ul>
        : <p className="text-sm text-text-secondary">{n < v.first_at ? `It starts after ${v.first_at} closed trades with a stop loss. Trades from MT5 and from the Replay page both count.`
          : 'Nothing it trusts yet. It only acts on a pattern that luck can hardly explain, which takes at least 30 trades.'}</p>}
      {rest.length > 0 && <>
        <h3 className="text-sm font-bold text-text-primary mt-5">Still watching</h3>
        <ul className="grid md:grid-cols-2 gap-x-8">{(all ? rest : rest.slice(0, 6)).map((l) => <Row key={l.key} l={l} acts={v.acts} />)}</ul>
        {rest.length > 6 && <button type="button" className="text-xs font-semibold text-trade-blue mt-2" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${rest.length}`}</button>}</>}
      <div className="text-xs text-text-secondary mt-4 pt-4 border-t border-trade-border space-y-1">
        {v.silent > 0 && <p className="text-trade-yellow">{v.silent} {v.silent === 1 ? 'trade has' : 'trades have'} no setup and no habit in the note, so TradeForge can't learn why {v.silent === 1 ? 'it' : 'they'} won or lost.</p>}
        {v.no_stop > 0 && <p>{v.no_stop} {v.no_stop === 1 ? 'trade' : 'trades'} without a stop loss can't be counted.</p>}
        {v.played_twice > 0 && <p>{v.played_twice} replay {v.played_twice === 1 ? 'trade is' : 'trades are'} left out, because you had already played those days.</p>}
        {words && <p>Setups and habits are often written down after the result, so they look clearer than they are. Only market, side, time and trading after a loss can change your lot size.</p>}
        <p>Replay has no nerves and no overnight fee, so a pattern only counts as working after 10 MT5 trades too.</p>
      </div>
    </Card>
  );
};

/** On the Day Desk: only what it is sure of. */
export const LearnedToday: React.FC<{ learned: NonNullable<import('./shared').Today['learned']>; acts: boolean }> = ({ learned, acts }) => (
  <Card title="Learned from you" icon={Brain} right={<Link to="/journal" className="text-xs text-trade-blue font-semibold">See all</Link>}>
    {learned.lessons.length ? <ul className="divide-y divide-trade-border -my-3">{learned.lessons.map((l) => <Row key={l.key} l={l} acts={acts} />)}</ul>
      : <p className="text-sm text-text-secondary">Nothing it trusts yet, after {learned.counted.mt5} MT5 and {learned.counted.replay} replay trades. Journal every trade to help it.</p>}
  </Card>
);
