import React, { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import api from '../api/client';

interface Trade {
  action: string;
  side: 'BUY' | 'SELL';
  entry_time: string;
  exit_time: string;
  entry_price: number;
  exit_price: number;
  exit_reason?: string;
  pnl: number;
  r_multiple: number;
}

interface BacktestResult {
  strategy_id: number;
  symbol: string;
  timeframe: string;
  start_date: string;
  end_date: string;
  initial_balance: number;
  final_balance: number;
  total_return: number;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  win_rate: number;
  profit_factor: number | null; // null when there were no losing trades
  profit_factor_r?: number | null;
  max_drawdown: number;
  total_r?: number;
  avg_r?: number;
  t_stat?: number | null;
  max_drawdown_r?: number;
  r_curve?: { timestamp: string; r: number }[];
  held_out_from?: string | null;
  signals_skipped?: { confidence: number; session: number; spread: number; news: number };
  total_profit: number;
  total_loss: number;
  trades: Trade[];
  equity_curve: { timestamp: string; balance: number }[];
  data_start?: string;
  data_end?: string;
  bars_tested?: number;
  assumptions?: {
    lot_size: number;
    stop_mode?: 'PIPS' | 'ATR';
    stop_loss_pips: number;
    take_profit_pips: number;
    atr_mult?: number;
    risk_reward?: number;
    spread_pips: number;
    spread_from_history?: boolean;
    max_spread_atr?: number | null;
    min_confidence?: number;
    fill: string;
  };
}

interface Strategy {
  id: number;
  name: string;
}

// The user's bots, used as one-click presets so a backtest runs exactly what the bot runs.
interface Bot {
  bot_id: number;
  strategy_id: number;
  symbol: string;
  timeframe: string;
  lot_size: number;
  min_confidence: number;
  stop_mode: 'PIPS' | 'ATR';
  stop_loss_pips: number;
  take_profit_pips: number;
  atr_mult: number;
  risk_reward: number;
  max_spread_atr: number | null;
  status: string;
  execution_mode: 'PAPER' | 'MT5';
}

const SYMBOLS = ['XAUUSD', 'EURUSD', 'GBPUSD', 'USDJPY', 'BTCUSD'];
const TIMEFRAMES: [string, string][] = [
  ['5m', '5 Minutes'],
  ['15m', '15 Minutes'],
  ['1h', '1 Hour'],
  ['4h', '4 Hours'],
  ['1d', 'Daily'],
];

const priceDigits = (symbol: string) =>
  symbol.includes('JPY') ? 3 : symbol.startsWith('XAU') || symbol.startsWith('BTC') ? 2 : 5;

const fmtR = (r: number | null | undefined, digits = 2) =>
  r === null || r === undefined ? '—' : `${r > 0 ? '+' : ''}${r.toFixed(digits)}R`;

const inputCls =
  'w-full bg-trade-bg border border-trade-border rounded-lg px-3 py-2 text-white focus:outline-none focus:border-blue-500';

const Backtest: React.FC = () => {
  const [searchParams] = useSearchParams();
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [bots, setBots] = useState<Bot[]>([]);
  const [selectedStrategy, setSelectedStrategy] = useState<number>(Number(searchParams.get('strategy')) || 6);
  const [symbol, setSymbol] = useState(searchParams.get('symbol') || 'XAUUSD');
  const [timeframe, setTimeframe] = useState(searchParams.get('timeframe') || '4h');
  const [startDate, setStartDate] = useState(() => {
    const d = new Date();
    d.setFullYear(d.getFullYear() - 1);
    return d.toISOString().split('T')[0];
  });
  const [endDate, setEndDate] = useState(() => new Date().toISOString().split('T')[0]);
  const [initialBalance, setInitialBalance] = useState(10000);
  const [lotSize, setLotSize] = useState(0.01);
  const [minConfidence, setMinConfidence] = useState(0.6);
  const [stopMode, setStopMode] = useState<'PIPS' | 'ATR'>('ATR');
  const [stopLossPips, setStopLossPips] = useState(50);
  const [takeProfitPips, setTakeProfitPips] = useState(100);
  const [atrMult, setAtrMult] = useState(2.5);
  const [riskReward, setRiskReward] = useState(2.0);
  const [maxSpreadAtr, setMaxSpreadAtr] = useState<number | null>(0.1);
  const [recordedSpread, setRecordedSpread] = useState(true);
  const [heldOut, setHeldOut] = useState(false);
  const [preset, setPreset] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<BacktestResult | null>(null);
  const [error, setError] = useState('');
  const [showAllTrades, setShowAllTrades] = useState(false);

  useEffect(() => {
    api
      .get('/api/v1/strategies')
      .then((r) => setStrategies(r.data || []))
      .catch((err) => console.error('Error fetching strategies:', err));
    api
      .get('/api/v1/bots')
      .then((r) => setBots(r.data?.bots || []))
      .catch((err) => console.error('Error fetching bots:', err));
  }, []);

  const applyBot = (botId: string) => {
    setPreset(botId);
    const bot = bots.find((b) => String(b.bot_id) === botId);
    if (!bot) return;
    setSelectedStrategy(bot.strategy_id);
    setSymbol(bot.symbol);
    setTimeframe(bot.timeframe);
    setLotSize(bot.lot_size);
    setMinConfidence(bot.min_confidence);
    setStopMode(bot.stop_mode);
    setStopLossPips(bot.stop_loss_pips);
    setTakeProfitPips(bot.take_profit_pips);
    setAtrMult(bot.atr_mult);
    setRiskReward(bot.risk_reward);
    setMaxSpreadAtr(bot.max_spread_atr);
  };

  // Any manual change means the form no longer matches the chosen bot.
  const edit = <T,>(setter: (v: T) => void) => (v: T) => {
    setPreset('');
    setter(v);
  };

  const strategyName = (id: number) => strategies.find((s) => s.id === id)?.name ?? `Strategy ${id}`;

  const runBacktest = async () => {
    setLoading(true);
    setError('');
    setResult(null);
    setShowAllTrades(false);

    try {
      const response = await api.post('/api/v1/backtest', {
        strategy_id: selectedStrategy,
        symbol,
        timeframe,
        start_date: startDate,
        end_date: endDate,
        initial_balance: initialBalance,
        lot_size: lotSize,
        min_confidence: minConfidence,
        stop_mode: stopMode,
        stop_loss_pips: stopLossPips,
        take_profit_pips: takeProfitPips,
        atr_mult: atrMult,
        risk_reward: riskReward,
        max_spread_atr: maxSpreadAtr,
        recorded_spread: recordedSpread,
        held_out: heldOut,
      });
      setResult(response.data);
    } catch (err: any) {
      console.error('Backtest Error:', err);
      if (err.response?.data?.detail) {
        const detail = err.response.data.detail;
        if (Array.isArray(detail)) {
          const messages = detail.map((d: any) => `${d.loc.join('.')}: ${d.msg}`).join(', ');
          setError(`Validation Error: ${messages}`);
        } else {
          setError(detail);
        }
      } else {
        setError(err.message || 'Failed to run backtest');
      }
    } finally {
      setLoading(false);
    }
  };

  const formatMoney = (value: number) =>
    new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value);

  const closed = result?.trades?.filter((t) => t.action === 'CLOSE') ?? [];
  const shownTrades = showAllTrades ? [...closed].reverse() : closed.slice(-20).reverse();
  const digits = priceDigits(result?.symbol ?? symbol);

  return (
    <div className="space-y-6 content-fade-in">
      <h1 className="text-2xl font-bold text-white">Backtesting</h1>

      {/* Configuration */}
      <div className="bg-trade-card rounded-xl p-6 border border-trade-border">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 mb-4">
          <h2 className="text-white font-semibold">Configuration</h2>
          <div className="sm:w-96">
            <label className="block text-gray-400 text-sm mb-1">Test one of my bots (same settings)</label>
            <select value={preset} onChange={(e) => applyBot(e.target.value)} className={inputCls}>
              <option value="">Custom settings</option>
              {bots.map((b) => (
                <option key={b.bot_id} value={b.bot_id}>
                  {b.symbol} {b.timeframe} {strategyName(b.strategy_id)} ·{' '}
                  {b.execution_mode === 'MT5' ? 'MT5 demo' : 'paper'} · {b.status === 'RUNNING' ? 'running' : 'stopped'}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          <div>
            <label className="block text-gray-400 text-sm mb-1">Strategy</label>
            <select
              value={selectedStrategy}
              onChange={(e) => edit(setSelectedStrategy)(Number(e.target.value))}
              className={inputCls}
            >
              {strategies.map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-gray-400 text-sm mb-1">Symbol</label>
            <select value={symbol} onChange={(e) => edit(setSymbol)(e.target.value)} className={inputCls}>
              {SYMBOLS.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-gray-400 text-sm mb-1">Timeframe</label>
            <select value={timeframe} onChange={(e) => edit(setTimeframe)(e.target.value)} className={inputCls}>
              {TIMEFRAMES.map(([v, label]) => (
                <option key={v} value={v}>{label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-gray-400 text-sm mb-1">Stops</label>
            <select
              value={stopMode}
              onChange={(e) => edit(setStopMode)(e.target.value as 'PIPS' | 'ATR')}
              className={inputCls}
            >
              <option value="ATR">ATR based</option>
              <option value="PIPS">Fixed pips</option>
            </select>
          </div>
          {stopMode === 'ATR' ? (
            <>
              <div>
                <label className="block text-gray-400 text-sm mb-1">Stop Loss (× ATR14)</label>
                <input type="number" step="0.1" min="0.5" max="10" value={atrMult}
                  onChange={(e) => edit(setAtrMult)(Number(e.target.value))} className={inputCls} />
              </div>
              <div>
                <label className="block text-gray-400 text-sm mb-1">Take Profit (R multiple)</label>
                <input type="number" step="0.5" min="0.5" max="10" value={riskReward}
                  onChange={(e) => edit(setRiskReward)(Number(e.target.value))} className={inputCls} />
              </div>
            </>
          ) : (
            <>
              <div>
                <label className="block text-gray-400 text-sm mb-1">Stop Loss (pips)</label>
                <input type="number" min="1" value={stopLossPips}
                  onChange={(e) => edit(setStopLossPips)(Number(e.target.value))} className={inputCls} />
              </div>
              <div>
                <label className="block text-gray-400 text-sm mb-1">Take Profit (pips)</label>
                <input type="number" min="1" value={takeProfitPips}
                  onChange={(e) => edit(setTakeProfitPips)(Number(e.target.value))} className={inputCls} />
              </div>
            </>
          )}
          <div>
            <label className="block text-gray-400 text-sm mb-1">Spread filter (skip if spread &gt; % of ATR)</label>
            <select
              value={maxSpreadAtr === null ? '' : String(maxSpreadAtr)}
              onChange={(e) => edit(setMaxSpreadAtr)(e.target.value === '' ? null : Number(e.target.value))}
              className={inputCls}
            >
              <option value="">Off</option>
              <option value="0.05">5% of ATR</option>
              <option value="0.1">10% of ATR (bot default)</option>
              <option value="0.15">15% of ATR</option>
              <option value="0.2">20% of ATR</option>
            </select>
          </div>
          <div>
            <label className="block text-gray-400 text-sm mb-1">Lot size</label>
            <input type="number" step="0.01" min="0.01" value={lotSize}
              onChange={(e) => edit(setLotSize)(Number(e.target.value))} className={inputCls} />
          </div>
          <div>
            <label className="block text-gray-400 text-sm mb-1">Min confidence</label>
            <input type="number" step="0.05" min="0" max="1" value={minConfidence}
              onChange={(e) => edit(setMinConfidence)(Number(e.target.value))} className={inputCls} />
          </div>
          <div>
            <label className="block text-gray-400 text-sm mb-1">Start Date</label>
            <input type="date" value={startDate} disabled={heldOut}
              onChange={(e) => setStartDate(e.target.value)} className={`${inputCls} disabled:opacity-50`} />
          </div>
          <div>
            <label className="block text-gray-400 text-sm mb-1">End Date</label>
            <input type="date" value={endDate} disabled={heldOut}
              onChange={(e) => setEndDate(e.target.value)} className={`${inputCls} disabled:opacity-50`} />
          </div>
          <div>
            <label className="block text-gray-400 text-sm mb-1">Initial Balance (USD, for the money columns)</label>
            <input type="number" value={initialBalance}
              onChange={(e) => setInitialBalance(Number(e.target.value))} className={inputCls} />
          </div>
        </div>

        <div className="flex flex-col sm:flex-row gap-4 mt-4 text-sm">
          <label className="flex items-start gap-2 text-gray-300">
            <input type="checkbox" checked={recordedSpread} onChange={(e) => setRecordedSpread(e.target.checked)}
              className="mt-1 rounded bg-trade-bg border-trade-border" />
            <span>
              Charge MT5's recorded spread per candle
              <span className="block text-gray-500 text-xs">Never less than the flat spread. Needs MT5 as the data source.</span>
            </span>
          </label>
          <label className="flex items-start gap-2 text-gray-300">
            <input type="checkbox" checked={heldOut} onChange={(e) => setHeldOut(e.target.checked)}
              className="mt-1 rounded bg-trade-bg border-trade-border" />
            <span>
              Held-out only: judge just the newest 30% of history
              <span className="block text-gray-500 text-xs">Same split as the held-out test. Dates are set for you.</span>
            </span>
          </label>
        </div>

        <button
          onClick={runBacktest}
          disabled={loading}
          className="mt-4 w-full bg-blue-600 text-white py-2 rounded-lg hover:bg-blue-700 transition disabled:opacity-50 flex items-center justify-center gap-2"
        >
          {loading ? 'Running Backtest...' : 'Run Backtest'}
        </button>
      </div>

      {error && (
        <div className="bg-red-500/20 border border-red-500 text-red-500 p-4 rounded-lg">{error}</div>
      )}

      {/* Results */}
      {result && (
        <div className="space-y-6">
          {/* R first: every trade risks the same, so R is what the strategy earned */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
            <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
              <p className="text-gray-400 text-sm">Total R</p>
              <p className={`text-2xl font-bold ${(result.total_r ?? 0) >= 0 ? 'text-green-500' : 'text-red-500'}`}>
                {fmtR(result.total_r, 1)}
              </p>
              <p className="text-gray-500 text-xs">{result.total_trades} trades</p>
            </div>
            <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
              <p className="text-gray-400 text-sm">Avg R per trade</p>
              <p className={`text-2xl font-bold ${(result.avg_r ?? 0) >= 0 ? 'text-green-500' : 'text-red-500'}`}>
                {fmtR(result.avg_r, 3)}
              </p>
            </div>
            <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
              <p className="text-gray-400 text-sm">t (luck check)</p>
              <p className="text-2xl font-bold text-white">
                {result.t_stat === null || result.t_stat === undefined ? '—' : result.t_stat.toFixed(2)}
              </p>
              <p className="text-gray-500 text-xs">
                {result.total_trades < 30 ? 'Under 30 trades: means little' : 'About 2+ is unlikely to be luck'}
              </p>
            </div>
            <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
              <p className="text-gray-400 text-sm">Max Drawdown</p>
              <p className="text-2xl font-bold text-white">
                {result.max_drawdown_r !== undefined ? `${result.max_drawdown_r.toFixed(1)}R` : '—'}
              </p>
              <p className="text-gray-500 text-xs">{result.max_drawdown.toFixed(1)}% of balance</p>
            </div>
            <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
              <p className="text-gray-400 text-sm">Win Rate</p>
              <p className="text-2xl font-bold text-blue-400">
                {result.total_trades > 0 ? `${result.win_rate.toFixed(1)}%` : '—'}
              </p>
              <p className="text-gray-500 text-xs">
                PF (R) {result.profit_factor_r === null || result.profit_factor_r === undefined ? '—' : result.profit_factor_r.toFixed(2)}
              </p>
            </div>
            <div className="bg-trade-card rounded-xl p-4 border border-trade-border">
              <p className="text-gray-400 text-sm">Money (USD)</p>
              <p className={`text-xl font-bold ${result.total_return >= 0 ? 'text-green-500' : 'text-red-500'}`}>
                {result.total_return >= 0 ? '+' : ''}{result.total_return.toFixed(2)}%
              </p>
              <p className="text-gray-500 text-xs">
                {formatMoney(result.initial_balance)} → {formatMoney(result.final_balance)}
              </p>
            </div>
          </div>

          {result.data_start && result.assumptions && (
            <p className="text-gray-500 text-xs">
              {result.held_out_from ? `Held-out test: only candles from ${result.held_out_from} on. ` : ''}
              Tested {result.bars_tested} candles from {new Date(result.data_start).toLocaleDateString()} to{' '}
              {result.data_end ? new Date(result.data_end).toLocaleDateString() : ''}. Lot {result.assumptions.lot_size},{' '}
              {result.assumptions.stop_mode === 'ATR'
                ? `SL ${result.assumptions.atr_mult}×ATR14 (SMC: structure stop), TP ${result.assumptions.risk_reward}R`
                : `SL ${result.assumptions.stop_loss_pips} pips, TP ${result.assumptions.take_profit_pips} pips`},{' '}
              {result.assumptions.spread_from_history
                ? `MT5 recorded spread per candle (at least ${Number(result.assumptions.spread_pips).toFixed(1)} pips)`
                : `flat spread ${Number(result.assumptions.spread_pips).toFixed(1)} pips`}
              {result.assumptions.max_spread_atr
                ? `, spread filter ${Math.round(result.assumptions.max_spread_atr * 100)}% of ATR (skipped ${result.signals_skipped?.spread ?? 0} signals)`
                : ', no spread filter'}
              . Fills: {result.assumptions.fill}. Past results don't predict future ones.
            </p>
          )}

          {/* Equity in R */}
          {result.r_curve && result.r_curve.length > 0 && (
            <div className="bg-trade-card rounded-xl p-6 border border-trade-border">
              <h3 className="text-white font-semibold mb-4">Cumulative R (one point per closed trade)</h3>
              {(() => {
                const pts = result.r_curve!;
                const values = [0, ...pts.map((p) => p.r)];
                const max = Math.max(...values);
                const min = Math.min(...values);
                const range = max - min || 1;
                const W = 1000;
                const H = 200;
                const x = (i: number) => (i / Math.max(values.length - 1, 1)) * W;
                const y = (v: number) => H - ((v - min) / range) * H;
                const path = values.map((v, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
                const final = values[values.length - 1];
                return (
                  <div className="relative">
                    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="w-full h-56">
                      <line x1="0" x2={W} y1={y(0)} y2={y(0)} stroke="#4b5563" strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
                      <path d={path} fill="none" stroke={final >= 0 ? '#00e676' : '#ff3d57'} strokeWidth="2" vectorEffect="non-scaling-stroke" />
                    </svg>
                    <div className="flex justify-between text-gray-500 text-xs mt-1">
                      <span>high {fmtR(max, 1)} · low {fmtR(min, 1)}</span>
                      <span>end {fmtR(final, 1)}</span>
                    </div>
                  </div>
                );
              })()}
            </div>
          )}

          {/* Trade History */}
          {closed.length > 0 && (
            <div className="bg-trade-card rounded-xl p-6 border border-trade-border">
              <div className="flex justify-between items-center mb-4">
                <h3 className="text-white font-semibold">
                  Trade History {showAllTrades ? `(all ${closed.length})` : `(last ${Math.min(20, closed.length)} of ${closed.length})`}
                </h3>
                {closed.length > 20 && (
                  <button onClick={() => setShowAllTrades(!showAllTrades)} className="text-xs text-blue-400 hover:text-blue-300">
                    {showAllTrades ? 'Show last 20' : 'Show all'}
                  </button>
                )}
              </div>
              <div className="overflow-x-auto max-h-[600px] overflow-y-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-gray-400 border-b border-trade-border">
                      <th className="text-left py-2">Entry Time</th>
                      <th className="text-left py-2">Side</th>
                      <th className="text-right py-2">Entry</th>
                      <th className="text-right py-2">Exit</th>
                      <th className="text-left py-2 pl-4">Exit by</th>
                      <th className="text-right py-2">R</th>
                      <th className="text-right py-2">P&L (USD)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shownTrades.map((trade, index) => (
                      <tr key={index} className="border-b border-trade-border/50">
                        <td className="py-2 text-gray-300">{new Date(trade.entry_time).toLocaleString()}</td>
                        <td className="py-2">
                          <span className={`px-2 py-1 rounded text-xs ${
                            trade.side === 'BUY' ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'
                          }`}>
                            {trade.side}
                          </span>
                        </td>
                        <td className="py-2 text-right text-gray-300">{trade.entry_price.toFixed(digits)}</td>
                        <td className="py-2 text-right text-gray-300">{trade.exit_price.toFixed(digits)}</td>
                        <td className="py-2 pl-4 text-gray-400 text-xs">{(trade.exit_reason || '').replace(/_/g, ' ')}</td>
                        <td className={`py-2 text-right font-medium ${trade.r_multiple >= 0 ? 'text-green-500' : 'text-red-500'}`}>
                          {fmtR(trade.r_multiple)}
                        </td>
                        <td className={`py-2 text-right ${trade.pnl >= 0 ? 'text-green-500' : 'text-red-500'}`}>
                          {formatMoney(trade.pnl)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default Backtest;
