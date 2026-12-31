import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bot, FlaskConical, LayoutDashboard, LineChart, TrendingUp } from 'lucide-react';
import toast from 'react-hot-toast';
import { desk } from '../api/client';

// The first TradeForge: its pages still work, its bots only trade while the switch is on.
interface State { on: boolean; bots: number; started: number; mt5: number }

const PAGES = [
  { path: '/dashboard', label: 'Dashboard', about: 'Paper account, orders and market overview', icon: LayoutDashboard },
  { path: '/strategies', label: 'Strategies', about: 'The eight original strategies and their results', icon: TrendingUp },
  { path: '/backtest', label: 'Backtest', about: 'Test one original strategy on one market', icon: FlaskConical },
  { path: '/bot-chart', label: 'Bot chart', about: 'The old chart: bot trades, RSI, MACD and Bollinger', icon: LineChart },
  { path: '/trading', label: 'Trading', about: 'Bots, paper orders and the MT5 panel', icon: Bot },
];

const Classic: React.FC = () => {
  const [state, setState] = useState<State | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      setState((await desk.classic()).data);
      setError('');
    } catch (err: any) {
      const d = err?.response?.data?.detail;
      setError(typeof d === 'string' ? d : 'The bot switch could not load. Is the backend running?');
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  const flip = async () => {
    if (!state) return;
    setBusy(true);
    try {
      setState((await desk.setClassic(!state.on)).data);
    } catch {
      toast.error('The switch did not change');
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl sm:text-4xl font-bold text-text-primary">Trade<span className="gradient-text">Forge</span> Classic</h1>
        <p className="text-sm text-text-secondary mt-1">The first TradeForge. Everything here still works.</p>
      </div>
      <section className="glass p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        {state ? (
          <>
            <div>
              <h2 className="text-base font-bold text-text-primary flex items-center gap-3">{state.on ? <span className="tf-ping text-trade-green" /> : <span className="w-2 h-2 rounded-full bg-text-tertiary/50" />}Old bots are {state.on ? 'on' : 'off'}</h2>
              <p className="text-sm text-text-secondary mt-1">
                {state.on ? `${state.started} of ${state.bots} bots are started and can open trades${state.mt5 ? `, ${state.mt5} of them in MT5` : ''}.`
                  : 'Your old bots can\'t open trades. Trades that are already open are still managed.'}
              </p>
            </div>
            <button className={state.on ? 'btn-primary' : 'btn-ghost'} onClick={flip} disabled={busy}>{state.on ? 'Switch the bots off' : 'Switch the bots on'}</button>
          </>
        ) : <p className={error ? 'text-sm text-trade-red' : 'text-sm text-text-secondary'}>{error || 'Checking the bots…'}</p>}
      </section>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-5 tf-in">
        {PAGES.map(({ path, label, about, icon: Icon }) => (
          <Link key={path} to={path} className="glass tf-lift p-5 flex items-start gap-4">
            <span className="w-10 h-10 rounded-xl bg-trade-blue/10 text-trade-blue flex items-center justify-center shrink-0"><Icon className="w-5 h-5" /></span>
            <span><span className="block font-bold text-text-primary">{label}</span><span className="block text-sm text-text-secondary mt-0.5">{about}</span></span>
          </Link>
        ))}
      </div>
    </div>
  );
};

export default Classic;
