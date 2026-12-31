import React, { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, CheckCircle2, Circle } from 'lucide-react';
import { Grow, burst } from '../components/life';
import Basics from './learn/Basics';
import Practice from './learn/Practice';
import Web from './learn/Web';
import { Quiz } from './learn/Quiz';
import { LESSONS, PARTS, type Block, type Lesson } from './learn/lessons';
import { Picture } from './learn/pictures';

const TABS = [['path', 'Lessons'], ['practice', 'Practice'], ['web', 'From the web'], ['basics', 'Basics']] as const;
const bold = (s: string) => s.split('**').map((x, i) => (i % 2 ? <b key={i} className="text-text-primary">{x}</b> : x));

const Piece: React.FC<{ b: Block }> = ({ b }) => {
  if (typeof b === 'string') return <p>{bold(b)}</p>;
  if ('h' in b) return <h3 className="text-lg font-bold text-text-primary pt-2">{b.h}</h3>;
  if ('eg' in b) return <p className="rounded-lg bg-trade-blue/10 px-4 py-3 text-text-primary"><span className="font-semibold">Example. </span>{b.eg}</p>;
  if ('list' in b) return <ul className="list-disc pl-5 space-y-1.5">{b.list.map((x) => <li key={x}>{bold(x)}</li>)}</ul>;
  if ('steps' in b) return <ol className="list-decimal pl-5 space-y-1.5">{b.steps.map((x) => <li key={x}>{bold(x)}</li>)}</ol>;
  if ('pic' in b) return <figure className="rounded-xl bg-trade-bg/70 p-3 sm:p-5"><Picture name={b.pic} /><figcaption className="text-xs text-center mt-3">{b.say}</figcaption></figure>;
  return (
    <div><table className="w-full text-sm"><thead><tr>{b.table.head.map((x) => <th key={x} className="text-left font-semibold text-text-primary py-2 pr-3 border-b border-trade-border align-bottom">{x}</th>)}</tr></thead>
      <tbody>{b.table.rows.map((r) => <tr key={r[0]} className="border-b border-trade-border/60">{r.map((x, i) => <td key={i} className={`py-2 pr-3 align-top ${i ? '' : 'text-text-primary'}`}>{x}</td>)}</tr>)}</tbody></table>
      {b.table.note && <p className="text-xs mt-2">{b.table.note}</p>}</div>
  );
};

const Reader: React.FC<{ lesson: Lesson; done: boolean; onDone: () => void; go: (id: string | null) => void }> = ({ lesson, done, onDone, go }) => {
  const [right, setRight] = useState<Set<number>>(new Set());
  const end = useRef<HTMLDivElement>(null);
  const i = LESSONS.indexOf(lesson), part = PARTS.find((p) => p.lessons.includes(lesson))!, next = LESSONS[i + 1];
  useEffect(() => { if (!done && right.size === lesson.checks.length) { onDone(); burst(end.current); } }, [right]);   // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <article className="glass p-5 sm:p-8 max-w-3xl mx-auto w-full">
      <button onClick={() => go(null)} className="text-sm text-text-secondary hover:text-text-primary flex items-center gap-1.5"><ArrowLeft className="w-4 h-4" />All lessons</button>
      <p className="text-xs text-text-secondary mt-5">{part.title}, {lesson.minutes} minutes{done && <span className="text-trade-green font-semibold"> · Done</span>}</p>
      <h2 className="text-2xl sm:text-3xl font-bold text-text-primary mt-1">{lesson.title}</h2>
      <p className="text-lg text-text-primary mt-3">{lesson.gist}</p>
      <div className="mt-6 space-y-4 text-[15px] leading-relaxed text-text-secondary">{lesson.body.map((b, n) => <Piece key={n} b={b} />)}</div>
      <div className="mt-8 grid sm:grid-cols-2 gap-4 text-sm text-text-secondary">
        <p className="rounded-xl border border-trade-green/30 p-4"><b className="block text-trade-green mb-1">Do this</b>{bold(lesson.use)}</p>
        <p className="rounded-xl border border-trade-yellow/30 p-4"><b className="block text-trade-yellow mb-1">Careful</b>{bold(lesson.careful)}</p>
      </div>
      <h3 className="text-lg font-bold text-text-primary mt-8 mb-3">Check yourself</h3>
      <div className="space-y-3">{lesson.checks.map((c, n) => <Quiz key={c.ask} check={c} onRight={() => setRight((s) => new Set(s).add(n))} />)}</div>
      <div ref={end} className="mt-6 flex flex-wrap items-center justify-between gap-3">
        {lesson.go ? <Link to={lesson.go.to} className="btn-ghost">{lesson.go.text}</Link> : <span />}
        {next && <button onClick={() => go(next.id)} className="btn-primary flex items-center gap-2">Next: {next.title}<ArrowRight className="w-4 h-4 shrink-0" /></button>}
      </div>
    </article>
  );
};

const Learn: React.FC = () => {
  const [params, setParams] = useSearchParams();
  const tab = TABS.find(([k]) => k === params.get('tab'))?.[0] ?? 'path', lesson = LESSONS.find((l) => l.id === params.get('lesson'));
  const [done, setDone] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem('tf-learn') || '[]'); } catch { return []; } });
  useEffect(() => { localStorage.setItem('tf-learn', JSON.stringify(done)); }, [done]);
  const go = (id: string | null) => { setParams(id ? { lesson: id } : {}); window.scrollTo(0, 0); };
  const count = LESSONS.filter((l) => done.includes(l.id)).length, next = LESSONS.find((l) => !done.includes(l.id));
  if (lesson) return <Reader key={lesson.id} lesson={lesson} done={done.includes(lesson.id)} onDone={() => setDone([...done, lesson.id])} go={go} />;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl sm:text-4xl font-bold text-text-primary">Learn <span className="gradient-text">your trade</span></h1>
        <p className="text-sm text-text-secondary mt-1.5">Candle Range, order flow and discipline, with numbers from your own markets.</p>
      </div>
      <div className="flex flex-wrap gap-1 border-b border-trade-border">{TABS.map(([k, name]) => (
        <button key={k} aria-current={tab === k ? 'page' : undefined} onClick={() => setParams(k === 'path' ? {} : { tab: k })} className={`px-3 sm:px-4 py-2.5 text-sm font-semibold border-b-2 -mb-px transition-colors ${tab === k ? 'border-trade-blue text-text-primary' : 'border-transparent text-text-secondary hover:text-text-primary'}`}>{name}</button>
      ))}</div>
      {tab === 'practice' ? <Practice /> : tab === 'web' ? <Web /> : tab === 'basics' ? <Basics /> : (
        <div className="space-y-5 tf-in">
          <section className="glass p-5 sm:p-6 flex flex-wrap gap-5 items-center justify-between">
            <div className="flex-1 min-w-[14rem]"><p className="text-sm text-text-secondary mb-2">{count} of {LESSONS.length} lessons done</p><Grow part={count / LESSONS.length} flow /></div>
            {next ? <button onClick={() => go(next.id)} className="btn-primary flex items-center gap-2">{count ? 'Continue' : 'Start'}: {next.title}<ArrowRight className="w-4 h-4 shrink-0" /></button> : <button onClick={() => setParams({ tab: 'practice' })} className="btn-primary">All done. Go and practise</button>}
          </section>
          {PARTS.map((p) => (
            <section key={p.id} className="glass p-5 sm:p-6">
              <h2 className="text-lg font-bold text-text-primary">{p.title}</h2><p className="text-sm text-text-secondary">{p.about}</p>
              <ul className="mt-3 divide-y divide-trade-border">{p.lessons.map((l) => (
                <li key={l.id}><button onClick={() => go(l.id)} className="w-full flex items-start gap-3 py-3.5 text-left group">
                  {done.includes(l.id) ? <CheckCircle2 className="w-5 h-5 mt-0.5 text-trade-green shrink-0" aria-label="Done" /> : <Circle className="w-5 h-5 mt-0.5 text-text-tertiary shrink-0" aria-label="Not done" />}
                  <span className="flex-1 min-w-0"><span className="block font-semibold text-text-primary group-hover:text-trade-blue transition-colors">{l.title}</span><span className="block text-sm text-text-secondary mt-0.5">{l.gist}</span></span>
                  <span className="text-xs text-text-secondary whitespace-nowrap mt-1">{l.minutes} min</span>
                </button></li>
              ))}</ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
};

export default Learn;
