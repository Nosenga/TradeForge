import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { Beaker, CalendarClock, Search } from 'lucide-react';
import { desk, kept } from '../../api/client';
import { Loading, Num, Ring, every } from '../../components/life';
import { Card, nice, problem, signed, tone } from './shared';
import type { Finder, Lab, LabStats, LabTest } from './shared';

const VERDICT = { PASS: ['Passed', 'text-trade-green'], CLOSE: ['Close', 'text-trade-yellow'], FAIL: ['Failed', 'text-trade-red'] } as const;
const DOT = { PASS: 'bg-trade-green', CLOSE: 'bg-trade-yellow', FAIL: 'bg-trade-red' } as const;
const PAPER: Record<string, string> = { PROVEN: 'Proven on paper', RETIRED: 'Retired' };

/** The average in each quarter of the whole price history: above the line made money, below it lost. */
const Periods: React.FC<{ rows: LabStats[] }> = ({ rows }) => {
  if (!rows?.length) return <span className="text-text-secondary">-</span>;
  const most = Math.max(0.1, ...rows.map((r) => Math.abs(r.avg)));
  const words = rows.map((r) => (r.n ? `${signed(r.avg)}R` : 'no trades')).join(', ');
  return (
    <span className="relative flex gap-1 h-7 w-16" role="img" aria-label={`Four periods: ${words}`} title={words}>
      <span className="absolute inset-x-0 top-1/2 h-px bg-trade-border-hover" />
      {rows.map((r, i) => <span key={i} className="relative flex-1"><span className={`absolute inset-x-0 ${r.avg >= 0 ? 'bottom-1/2 rounded-t-sm bg-trade-green' : 'top-1/2 rounded-b-sm bg-trade-red'}`} style={{ height: `${(Math.abs(r.avg) / most) * 50}%` }} /></span>)}
    </span>
  );
};

const FinderCard: React.FC<{ finder: Finder; job: Lab['job']; running: boolean; start: (job: () => Promise<unknown>) => Promise<boolean> }> = ({ finder, job, running, start }) => {
  const [text, setText] = useState('');
  const ready = finder.ai.length > 0;
  const read = async () => { if (await start(() => desk.readStrategy(text.trim()))) setText(''); };
  return (
    <Card title="Strategy finder" icon={Search} right={<button className="btn-primary text-sm" onClick={() => start(desk.findStrategies)} disabled={running}>{job === 'find' ? 'Searching…' : 'Find new strategies'}</button>}>
      <p className="text-sm text-text-secondary">Once a week it searches the web, turns what it reads into rules, tests them on your five markets and tries new combinations.</p>
      {ready
        ? <p className="text-sm text-text-secondary mt-2">Pages are read by {finder.ai.join(', then ')}.{finder.last && ` Last round: ${new Date(finder.last).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}.`}</p>
        : <p className="text-sm text-trade-yellow mt-2">It can't read pages yet. Add a free GEMINI_API_KEY or GROQ_API_KEY to Backend/engine/.env and refresh this page. Testing and combining work without it.</p>}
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
  const [data, setData] = useState<Lab | null>(() => kept.get('lab') ?? null);
  const [error, setError] = useState('');
  const [all, setAll] = useState(false);
  const [market, setMarket] = useState('');
  const load = useCallback(async () => {
    try {
      const fresh = (await desk.lab()).data;
      kept.set('lab', fresh);
      setData(fresh);
      setError('');
    } catch (err) {
      setError(problem(err, 'The lab could not load. Is the backend running?'));
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!data?.running) return;
    return every(load, 4000);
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
  if (!data) return error ? <p className="text-trade-red">{error}</p> : <Loading />;
  const count = (v: string) => data.tests.filter((t) => t.verdict === v).length;
  const first = (t: LabTest) => (t.recipe === 'candle_range' ? 0 : 1);           // main method on top, then by exam strength
  const markets = [...new Set(data.tests.map((t) => t.symbol))];
  const rows = data.tests.filter((t) => (all || t.verdict !== 'FAIL' || t.recipe === 'candle_range') && (!market || t.symbol === market)).sort((a, b) => first(a) - first(b));
  const paper = [...data.frozen].sort((a, b) => (b.weight ?? 0) - (a.weight ?? 0));
  return (
    <div className="space-y-5 tf-in">
      {data.running && <div className="tf-working" role="status" aria-label="The lab is working" />}
      {error && <p className="text-sm text-trade-red">{error}</p>}
      <section className="glass tf-hero p-5 sm:p-7" style={{ '--mood': '#8b5cf6' } as React.CSSProperties}>
        <div className="flex flex-col lg:flex-row justify-between gap-6">
          <div className="flex-1 min-w-0">
            {data.tests.length === 0 ? <h2 className="text-xl font-bold">Nothing tested yet</h2> : (<>
              <div className="flex gap-8 sm:gap-12">
                {(['PASS', 'CLOSE', 'FAIL'] as const).map((v) => (
                  <div key={v}><p className="text-3xl sm:text-4xl font-bold font-mono text-text-primary"><Num value={count(v)} show={(n) => String(Math.round(n))} /></p>
                    <p className="flex items-center gap-2 text-sm text-text-secondary mt-1"><span className={`w-2 h-2 rounded-full ${DOT[v]}`} />{VERDICT[v][0]}</p></div>
                ))}
              </div>
              <div className="flex gap-0.5 h-2 mt-5" aria-hidden="true">
                {(['PASS', 'CLOSE', 'FAIL'] as const).filter(count).map((v) => <span key={v} className={`h-2 rounded-full tf-grow ${DOT[v]}`} style={{ width: `${(count(v) / data.tests.length) * 100}%` }} />)}
              </div></>)}
          </div>
          <div className="lg:text-right shrink-0">
            <button className="btn-ghost" onClick={() => start(desk.runLab)} disabled={data.running}>{data.job === 'test' ? 'Testing…' : 'Test again with new prices'}</button>
            <p className="text-xs text-text-secondary mt-2">{data.failed ? 'The last run stopped with an error. See the backend window.' : data.updated ? `Updated ${new Date(data.updated).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}` : ''}</p>
          </div>
        </div>
        <p className="text-sm text-text-secondary mt-5 max-w-3xl">Settings are picked on the older 70% of the price history. The newest 30% is the exam, with HFM's costs. The more ideas are tried, the harder it is to pass: the mark is now t {data.pass_mark.toFixed(1)}. A pass still has to prove itself on paper.</p>
      </section>
      <FinderCard finder={data.finder} job={data.job} running={data.running} start={start} />
      {paper.length > 0 && (
        <Card title="Being tested on paper" icon={CalendarClock}>
          <ul className="grid sm:grid-cols-2 gap-3">{paper.map((f) => (
            <li key={f.recipe + f.symbol} className="tf-lift flex items-center gap-4 rounded-xl border border-trade-border bg-trade-bg/40 p-3.5 min-w-0">
              <Ring part={f.forward.n / 50} size={50} width={4} color={f.status === 'PROVEN' ? '#00e676' : f.status === 'RETIRED' ? '#ff3d57' : undefined}><span className="text-xs font-mono text-text-primary">{f.forward.n}</span></Ring>
              <span className="min-w-0 text-sm">
                <span className="block text-text-primary">{data.recipes[f.recipe]?.name ?? f.recipe}</span>
                <span className="block text-xs text-text-secondary mt-0.5">{nice(f.symbol)}{f.from && `, from ${f.from}`}. {f.status !== 'PAPER' && `${PAPER[f.status] ?? f.status}. `}{f.forward.n} of 50 new trades{f.forward.n > 0 && <>, <span className={`font-mono ${tone(f.forward.avg)}`}>{signed(f.forward.avg)}R</span> average</>}{!!f.weight && <b className="text-trade-green">, weight {Math.round(f.weight * 100)}%</b>}</span>
              </span>
            </li>
          ))}</ul>
          <p className="text-xs text-text-secondary mt-4">{paper.some((f) => f.weight) ? 'Weight shows how much each strategy has earned your trust. It shifts slowly, on new trades only.' : 'None has earned any weight yet. That takes at least 20 new trades and a profit.'}</p>
        </Card>
      )}
      <Card title="Results" icon={Beaker} right={<button className="text-xs text-trade-blue font-semibold" onClick={() => setAll(!all)}>{all ? 'Hide the failures' : `Show all ${data.tests.length}`}</button>}>
        <div className="flex flex-wrap gap-2 mb-4" role="group" aria-label="Market">
          {['', ...markets].map((m) => <button key={m} onClick={() => setMarket(m)} aria-pressed={market === m}
            className={`rounded-full px-3 py-1.5 text-xs font-semibold border transition-colors ${market === m ? 'bg-trade-blue/15 border-trade-blue/50 text-text-primary' : 'border-trade-border text-text-secondary hover:text-text-primary'}`}>{m ? nice(m) : 'All markets'}</button>)}
        </div>
        <div className="overflow-x-auto"><table className="w-full text-sm min-w-[58rem]">
          <thead><tr className="text-text-secondary text-xs text-left"><th className="font-medium py-1 w-64">Idea</th><th className="font-medium">Market</th><th className="font-medium">Verdict</th>
            <th className="font-medium text-right">Exam average</th><th className="font-medium text-right">Exam trades</th><th className="font-medium text-right px-6">Won</th><th className="font-medium w-24">4 periods</th><th className="font-medium">What held it back</th></tr></thead>
          <tbody>{rows.map((t) => {
            const r = data.recipes[t.recipe];
            return (
              <tr key={t.recipe + t.symbol} className="border-t border-trade-border align-top hover:bg-trade-elevated/40 transition-colors">
                <td className="py-2.5 pr-4 max-w-[18rem]"><p className="text-text-primary">{r?.name ?? t.recipe}</p>
                  <p className="text-xs text-text-secondary break-words">{r && r.kind === 'mix' && 'Combination made by the lab'}{r?.kind === 'web' && r.url && 'Found online: '}{r?.url && r.kind !== 'mix' ? <a className="underline" href={r.url} target="_blank" rel="noreferrer">{r.source}</a> : r?.kind !== 'mix' && r?.source}</p></td>
                <td className="py-2.5 pr-3">{nice(t.symbol)}</td>
                <td className={`py-2.5 pr-3 font-semibold ${VERDICT[t.verdict][1]}`}>{VERDICT[t.verdict][0]}</td>
                <td className={`py-2.5 text-right font-mono ${tone(t.exam.n ? t.exam.avg : null)}`}>{t.exam.n ? `${signed(t.exam.avg)}R` : '-'}</td>
                <td className="py-2.5 text-right font-mono">{t.exam.n || '-'}</td><td className="py-2.5 text-right font-mono px-6">{t.exam.n ? `${Math.round(t.exam.win)}%` : '-'}</td>
                <td className="py-2.5 pr-5"><Periods rows={t.windows} /></td>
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

export default LabTab;
