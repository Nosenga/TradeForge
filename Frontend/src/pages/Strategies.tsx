import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  BarChart3,
  PlayCircle,
  Eye,
  Clock,
  Radio,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
} from 'lucide-react';
import api from '../api/client';
import { SkeletonStats, SkeletonStrategyCard } from '../components/Skeleton';

// One market/timeframe from Docs/strategy-holdout.csv (tuned on the older 70%
// of history, judged only on the newest 30%). Numbers are in R.
interface HeldOutRow {
  symbol: string;
  timeframe: string;
  test_from: string | null;
  test_to: string | null;
  variant: string | null;
  test_trades: number;
  test_win_pct: number | null;
  test_avg_r: number | null;
  test_total_r: number | null;
  test_t: number | null;
  test_dd_r: number | null;
  market_move_pct: number | null;
  held_up: boolean;
  note: string;
}

interface RunningBot {
  bot_id: number;
  symbol: string;
  timeframe: string;
  execution_mode: 'PAPER' | 'MT5';
  lot_size: number | null;
  held_up: boolean | null;
}

interface Strategy {
  id: number;
  name: string;
  description: string;
  timeframe: string;
  indicators: string[];
  status: 'LIVE_DEMO' | 'PAPER' | 'OFF';
  is_active: boolean;
  running_bots: RunningBot[];
  held_out: {
    tested: boolean;
    combinations: number;
    held_up: number;
    best: HeldOutRow | null;
    rows: HeldOutRow[];
  };
}

const fmtR = (r: number | null | undefined, digits = 2) =>
  r === null || r === undefined ? '—' : `${r > 0 ? '+' : ''}${r.toFixed(digits)}R`;

const rColor = (r: number | null | undefined) =>
  r === null || r === undefined ? 'text-gray-400' : r > 0 ? 'text-green-400' : r < 0 ? 'text-red-400' : 'text-gray-300';

const STATUS_BADGE: Record<Strategy['status'], { label: string; cls: string }> = {
  LIVE_DEMO: { label: 'Live · MT5 demo', cls: 'bg-green-500/20 text-green-400' },
  PAPER: { label: 'Running · paper', cls: 'bg-blue-500/20 text-blue-400' },
  OFF: { label: 'Off', cls: 'bg-gray-500/20 text-gray-400' },
};

// Running strategies first, then by best held-out average R.
const rank = (s: Strategy) =>
  (s.status === 'OFF' ? 0 : 1000) + (s.held_out.best?.test_avg_r ?? -999);

const Strategies: React.FC = () => {
  const navigate = useNavigate();
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [expanded, setExpanded] = useState<number | null>(null);

  useEffect(() => {
    fetchStrategies();
  }, []);

  const fetchStrategies = async () => {
    setLoading(true);
    setError('');
    try {
      const response = await api.get('/api/v1/strategies');
      const list: Strategy[] = response.data || [];
      setStrategies([...list].sort((a, b) => rank(b) - rank(a)));
    } catch (err: any) {
      console.error('Error fetching strategies:', err);
      setError('Could not load strategies. Is the backend running?');
    } finally {
      setLoading(false);
    }
  };

  const openBacktest = (s: Strategy, row?: HeldOutRow | RunningBot) => {
    const params = new URLSearchParams({ strategy: String(s.id) });
    if (row) {
      params.set('symbol', row.symbol);
      params.set('timeframe', row.timeframe);
    }
    navigate(`/backtest?${params.toString()}`);
  };

  const running = strategies.filter((s) => s.status !== 'OFF');
  const tested = strategies.filter((s) => s.held_out.tested);
  const heldUpCombos = tested.reduce((acc, s) => acc + s.held_out.held_up, 0);
  const totalCombos = tested.reduce((acc, s) => acc + s.held_out.combinations, 0);
  const riskyBots = running.flatMap((s) => s.running_bots.filter((b) => b.held_up === false).map((b) => ({ s, b })));

  return (
    <div className="space-y-6 content-fade-in">
      {/* Header */}
      <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-2">
        <h1 className="text-2xl font-bold text-white">Trading Strategies</h1>
        <p className="text-gray-500 text-xs max-w-md">
          Results are from the held-out test: tuned on the older 70% of history, judged only on the
          newest 30%. Measured in R (1R = the amount risked per trade). Past results don't predict future ones.
        </p>
      </div>

      {/* Stats Summary */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
          <p className="text-gray-400 text-sm">Running now</p>
          <p className="text-white text-2xl font-bold">
            {running.length} <span className="text-gray-500 text-base">of {strategies.length}</span>
          </p>
        </div>
        <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
          <p className="text-gray-400 text-sm">Your running bots</p>
          <p className="text-white text-sm font-medium mt-1">
            {running.length === 0
              ? 'None'
              : running
                  .flatMap((s) => s.running_bots.map((b) => `${b.symbol} ${b.timeframe} ${s.name}`))
                  .join(' · ')}
          </p>
        </div>
        <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
          <p className="text-gray-400 text-sm">Held up out of sample</p>
          <p className="text-white text-2xl font-bold">
            {totalCombos > 0 ? (
              <>
                {heldUpCombos} <span className="text-gray-500 text-base">of {totalCombos} tests</span>
              </>
            ) : (
              'Not tested'
            )}
          </p>
        </div>
        <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
          <p className="text-gray-400 text-sm">Best held-out result</p>
          {(() => {
            const best = tested
              .filter((s) => s.held_out.best)
              .sort((a, b) => (b.held_out.best!.test_avg_r ?? 0) - (a.held_out.best!.test_avg_r ?? 0))[0];
            return best ? (
              <p className="text-white text-sm font-medium mt-1">
                {best.name} · {best.held_out.best!.symbol} {best.held_out.best!.timeframe}{' '}
                <span className={rColor(best.held_out.best!.test_avg_r)}>
                  {fmtR(best.held_out.best!.test_avg_r)}/trade
                </span>
              </p>
            ) : (
              <p className="text-white text-lg font-bold">Run holdout_strategies.py</p>
            );
          })()}
        </div>
      </div>

      {riskyBots.length > 0 && (
        <div className="flex items-start gap-2 bg-yellow-500/10 border border-yellow-500/30 text-yellow-300 text-sm rounded-lg p-3">
          <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
          <span>
            Running on a market that did not hold up in the held-out test:{' '}
            {riskyBots.map(({ s, b }) => `${s.name} ${b.symbol} ${b.timeframe}`).join(', ')}.
          </span>
        </div>
      )}

      {/* Strategies Grid */}
      {loading ? (
        <div className="space-y-6">
          <SkeletonStats count={4} />
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {[1, 2, 3, 4].map((i) => (
              <SkeletonStrategyCard key={i} />
            ))}
          </div>
        </div>
      ) : error ? (
        <div className="flex items-center justify-center h-64 text-red-500">{error}</div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {strategies.map((strategy) => {
            const ho = strategy.held_out;
            const best = ho.best;
            const badge = STATUS_BADGE[strategy.status];
            const verdict = !ho.tested
              ? { icon: <BarChart3 className="w-5 h-5 text-gray-400" />, text: 'Not held-out tested', cls: 'text-gray-400' }
              : ho.held_up > 0
                ? { icon: <ShieldCheck className="w-5 h-5 text-green-400" />, text: `Held up on ${ho.held_up} of ${ho.combinations}`, cls: 'text-green-400' }
                : { icon: <ShieldAlert className="w-5 h-5 text-red-400" />, text: `Held up on 0 of ${ho.combinations}`, cls: 'text-red-400' };
            const isOpen = expanded === strategy.id;
            return (
              <div
                key={strategy.id}
                className={`bg-trade-card rounded-xl p-6 border transition ${
                  strategy.status === 'OFF' ? 'border-trade-border opacity-80' : 'border-green-500/40'
                } hover:border-blue-500/50`}
              >
                {/* Header */}
                <div className="flex justify-between items-start mb-3 gap-2">
                  <div className="flex items-center gap-2">
                    {verdict.icon}
                    <h3 className="text-white font-semibold">{strategy.name}</h3>
                  </div>
                  <span className={`text-xs px-2 py-1 rounded-full whitespace-nowrap flex items-center gap-1 ${badge.cls}`}>
                    {strategy.status !== 'OFF' && <Radio className="w-3 h-3" />}
                    {badge.label}
                  </span>
                </div>

                <p className="text-gray-400 text-sm mb-3">{strategy.description}</p>

                {strategy.running_bots.length > 0 && (
                  <p className="text-xs text-gray-300 mb-3">
                    Running:{' '}
                    {strategy.running_bots
                      .map((b) => `${b.symbol} ${b.timeframe} (${b.execution_mode === 'MT5' ? 'MT5 demo' : 'paper'}${b.lot_size ? `, ${b.lot_size} lots` : ''})`)
                      .join(', ')}
                  </p>
                )}

                {/* Metrics: best held-out market/timeframe */}
                <div className="grid grid-cols-4 gap-2 mb-3">
                  <div className="bg-trade-bg/50 rounded-lg p-2 text-center">
                    <div className="flex items-center justify-center gap-1 text-gray-400 text-xs">
                      <Clock className="w-3 h-3" />
                      <span>Best on</span>
                    </div>
                    <p className="text-white text-sm font-medium">{best ? `${best.symbol} ${best.timeframe}` : '—'}</p>
                  </div>
                  <div className="bg-trade-bg/50 rounded-lg p-2 text-center">
                    <p className="text-gray-400 text-xs">Avg R</p>
                    <p className={`text-sm font-medium ${rColor(best?.test_avg_r)}`}>{fmtR(best?.test_avg_r)}</p>
                  </div>
                  <div className="bg-trade-bg/50 rounded-lg p-2 text-center">
                    <p className="text-gray-400 text-xs">Total R</p>
                    <p className={`text-sm font-medium ${rColor(best?.test_total_r)}`}>{fmtR(best?.test_total_r, 1)}</p>
                  </div>
                  <div className="bg-trade-bg/50 rounded-lg p-2 text-center">
                    <p className="text-gray-400 text-xs">Trades</p>
                    <p className="text-white text-sm font-medium">{best?.test_trades ?? '—'}</p>
                  </div>
                </div>
                <p className={`text-xs mb-3 ${verdict.cls}`}>
                  {verdict.text}
                  {best?.test_t !== null && best?.test_t !== undefined && (
                    <span className="text-gray-500"> · best t {best.test_t.toFixed(2)} (about 2+ is unlikely to be luck)</span>
                  )}
                </p>

                {ho.rows.length > 0 && (
                  <button
                    onClick={() => setExpanded(isOpen ? null : strategy.id)}
                    className="text-xs text-blue-400 hover:text-blue-300 mb-3"
                  >
                    {isOpen ? 'Hide' : 'Show'} all {ho.rows.length} held-out results
                  </button>
                )}
                {isOpen && (
                  <div className="overflow-x-auto mb-4">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="text-gray-400 border-b border-trade-border">
                          <th className="text-left py-1">Market</th>
                          <th className="text-right py-1">Trades</th>
                          <th className="text-right py-1">Avg R</th>
                          <th className="text-right py-1">Total R</th>
                          <th className="text-right py-1">t</th>
                          <th className="text-right py-1">Held up</th>
                          <th className="py-1"></th>
                        </tr>
                      </thead>
                      <tbody>
                        {ho.rows.map((r) => (
                          <tr key={`${r.symbol}-${r.timeframe}`} className="border-b border-trade-border/50">
                            <td className="py-1 text-gray-300" title={`${r.test_from} to ${r.test_to}${r.note ? ` · ${r.note}` : ''}`}>
                              {r.symbol} {r.timeframe}
                            </td>
                            <td className="py-1 text-right text-gray-300">{r.test_trades}</td>
                            <td className={`py-1 text-right ${rColor(r.test_avg_r)}`}>{fmtR(r.test_avg_r)}</td>
                            <td className={`py-1 text-right ${rColor(r.test_total_r)}`}>{fmtR(r.test_total_r, 1)}</td>
                            <td className="py-1 text-right text-gray-400">{r.test_t ?? '—'}</td>
                            <td className="py-1 text-right">{r.held_up ? <span className="text-green-400">yes</span> : <span className="text-gray-500">no</span>}</td>
                            <td className="py-1 text-right">
                              <button onClick={() => openBacktest(strategy, r)} className="text-blue-400 hover:text-blue-300">
                                Test
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* Indicators */}
                <div className="flex flex-wrap gap-1 mb-4">
                  {strategy.indicators.map((indicator, index) => (
                    <span key={index} className="text-xs px-2 py-1 bg-blue-500/10 text-blue-400 rounded-full">
                      {indicator}
                    </span>
                  ))}
                </div>

                {/* Actions */}
                <div className="flex gap-3">
                  <button
                    onClick={() => navigate('/bot-chart')}
                    className="flex-1 flex items-center justify-center gap-2 px-4 py-2 bg-trade-bg border border-trade-border text-gray-300 rounded-lg hover:bg-trade-border transition text-sm"
                  >
                    <Eye className="w-4 h-4" />
                    View on Chart
                  </button>
                  <button
                    onClick={() => openBacktest(strategy, strategy.running_bots[0] ?? best ?? undefined)}
                    className="flex-1 flex items-center justify-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition text-sm"
                  >
                    <PlayCircle className="w-4 h-4" />
                    Backtest
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default Strategies;
