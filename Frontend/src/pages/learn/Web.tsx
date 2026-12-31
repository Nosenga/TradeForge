import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import toast from 'react-hot-toast';
import { Bot, ExternalLink, Search } from 'lucide-react';
import { desk } from '../../api/client';
import { Loading } from '../../components/life';
import { nice, problem, signed, when } from '../desk/shared';
import { Quiz } from './Quiz';
import type { Check } from './lessons';

interface WebLesson {
  id: string; title: string; idea: string; points: { text: string; quote: string }[]; use: string; careful: string; check: Check | null; topic: string;
  url: string; site: string; page: string; at: string; hidden: boolean; tests: { name: string; symbol: string; verdict: 'PASS' | 'CLOSE' | 'FAIL'; avg: number; n: number }[];
}
interface Data { lessons: WebLesson[]; note: string | null; last: string | null; refused: { at: string; title: string; url: string; why: string }[]; ai: string[]; running: boolean; writing: boolean; waiting: number }
const TOPIC: Record<string, string> = { candle_range: 'Candle Range', order_flow: 'Order flow', sessions: 'Time of day', markets: 'Your markets', risk: 'Risk', mind: 'Discipline', testing: 'Testing', execution: 'Entries and orders' };
const safe = (url: string) => (/^https:\/\//.test(url) ? url : undefined);

const Web: React.FC = () => {
  const [d, setD] = useState<Data | null>(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState<string | null>(null);
  const [topic, setTopic] = useState('');
  const load = useCallback(async () => { try { setD((await desk.learn()).data); setError(''); } catch (e) { setError(problem(e, 'The lessons could not load. Is the backend running?')); } }, []);
  useEffect(() => { load(); const t = window.setInterval(() => { if (!document.hidden) load(); }, 15000); return () => clearInterval(t); }, [load]);

  const find = async () => { try { await desk.findLessons(); toast.success('Reading. This can take 15 minutes'); load(); } catch (e) { toast.error(problem(e, 'It could not start')); } };
  const hide = async (x: WebLesson, hidden: boolean) => {
    try { await desk.hideLesson(x.id, hidden); await load(); if (hidden) toast((t) => <span>Hidden. <button className="underline font-semibold" onClick={() => { toast.dismiss(t.id); hide(x, false); }}>Undo</button></span>); }
    catch (e) { toast.error(problem(e, 'That was not saved')); }
  };
  if (!d) return error ? <p className="glass p-6 text-sm text-text-secondary">{error}</p> : <Loading />;
  const all = d.lessons.filter((x) => !x.hidden), topics = [...new Set(all.map((x) => x.topic))], list = all.filter((x) => !topic || x.topic === topic);
  return (
    <div className="space-y-5">
      <section className="glass p-5 sm:p-6">
        <div className="flex flex-wrap gap-4 justify-between items-start">
          <div className="max-w-2xl"><h2 className="text-lg font-bold text-text-primary">Lessons the AI found worth keeping</h2>
            <p className="text-sm text-text-secondary mt-1">Every week the finder reads new pages. If a page teaches something you can use, a free AI writes a short lesson from it and a second check compares it with the page. AI can still get things wrong, so open the source before you rely on a lesson.</p></div>
          <button onClick={find} disabled={d.running || !d.ai.length} className="btn-primary flex items-center gap-2 disabled:opacity-50"><Search className="w-4 h-4" />{d.writing ? 'Reading…' : d.running ? 'The lab is busy' : 'Find new lessons'}</button>
        </div>
        <p className="text-xs text-text-secondary mt-3">{!d.ai.length ? 'No AI key is set, so no new lessons can be written. The rest of this page works without it.' : `${d.note ?? 'No round finished yet'}${d.last ? ` (${when(d.last)})` : ''}. ${d.waiting} page${d.waiting === 1 ? '' : 's'} still to read.`}</p>
      </section>
      {topics.length > 1 && <div className="flex flex-wrap gap-2">{['', ...topics].map((t) => <button key={t} aria-pressed={topic === t} onClick={() => setTopic(t)} className={`px-3 py-1.5 rounded-lg text-xs font-semibold ${topic === t ? 'bg-trade-blue/20 text-text-primary' : 'text-text-secondary hover:text-text-primary'}`}>{t ? TOPIC[t] ?? t : 'All'}</button>)}</div>}
      {!list.length && <p className="glass p-6 text-sm text-text-secondary">No lessons yet. {d.writing ? 'The AI is reading now, and this page updates by itself.' : 'Most pages aren\'t worth one, so this fills up slowly.'}</p>}
      {list.map((x) => (
        <article key={x.id} className="glass p-5 sm:p-6">
          <button className="w-full text-left" aria-expanded={open === x.id} onClick={() => setOpen(open === x.id ? null : x.id)}>
            <span className="flex flex-wrap gap-2 items-center text-xs text-text-secondary"><span className="flex items-center gap-1 text-trade-blue font-semibold"><Bot className="w-3.5 h-3.5" />Written by AI</span><span>{TOPIC[x.topic] ?? x.topic}</span><span>{x.site || 'Pasted by you'}</span><span>{when(x.at)}</span></span>
            <span className="block text-lg font-bold text-text-primary mt-1.5">{x.title}</span><span className="block text-sm text-text-secondary mt-1">{x.idea}</span>
          </button>
          {open === x.id && (
            <div className="mt-4 pt-4 border-t border-trade-border text-sm text-text-secondary space-y-4 max-w-3xl">
              <ul className="space-y-3">{x.points.map((p) => <li key={p.text} className="pl-4 border-l-2 border-trade-blue/40"><span className="text-text-primary">{p.text}</span><details className="mt-1 text-xs"><summary className="cursor-pointer">What the page says</summary><q className="block mt-1 italic">{p.quote}</q></details></li>)}</ul>
              <p><b className="text-trade-green">Use it: </b>{x.use}</p><p><b className="text-trade-yellow">Careful: </b>{x.careful}</p>
              {x.tests.length > 0 && <div className="rounded-lg bg-trade-bg p-3"><p className="font-semibold text-text-primary mb-1">What our lab found for the strategy on this page</p>{x.tests.slice(0, 5).map((t) => <p key={t.name + t.symbol} className="flex justify-between gap-3 text-xs py-0.5"><span>{t.name}, {nice(t.symbol)}</span><span className="font-mono whitespace-nowrap">{t.verdict === 'PASS' ? 'passed' : t.verdict === 'CLOSE' ? 'close' : 'failed'}, {signed(t.avg)}R over {t.n}</span></p>)}<Link to="/lab" className="text-xs text-trade-blue font-semibold">Strategy lab</Link></div>}
              {x.check && <Quiz check={x.check} />}
              <p className="text-xs">Numbers in this lesson are the article's own claims, not tested by us unless it says so above.</p>
              <div className="flex flex-wrap items-center gap-4">{safe(x.url) && <a href={safe(x.url)} target="_blank" rel="noopener noreferrer" className="text-trade-blue font-semibold flex items-center gap-1">Read the source<ExternalLink className="w-3.5 h-3.5" /></a>}<button onClick={() => hide(x, true)} className="text-text-secondary hover:text-text-primary">Not useful, hide it</button></div>
            </div>
          )}
        </article>
      ))}
      {d.refused.length > 0 && <details className="glass p-5 text-sm text-text-secondary"><summary className="cursor-pointer font-semibold text-text-primary">Pages it read but didn't keep</summary><ul className="mt-3 space-y-2.5">{d.refused.map((r) => <li key={r.at + r.url}>{safe(r.url) ? <a className="text-text-primary hover:text-trade-blue" href={safe(r.url)} target="_blank" rel="noopener noreferrer">{r.title}</a> : r.title}<span className="block text-xs break-words">{r.why}</span></li>)}</ul></details>}
    </div>
  );
};

export default Web;
