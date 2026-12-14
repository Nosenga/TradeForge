import { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { MonitorSmartphone, OctagonX, RefreshCw } from 'lucide-react';
import { mt5 } from '../api/client';

interface Mt5Account {
  login: number;
  server: string;
  currency: string;
  trade_mode: string;
  auto_login?: boolean;
  balance: number;
  equity: number;
  margin_free: number;
}

interface Mt5Position {
  ticket: number;
  symbol: string;
  action: string;
  lots: number;
  entry_price: number;
  stop_loss: number | null;
  take_profit: number | null;
  profit: number;
}

interface Mt5Status {
  connected: boolean;
  error?: string;
  account?: Mt5Account;
  positions?: Mt5Position[];
  limits: {
    live_trading_enabled: boolean;
    max_lot_size: number;
    max_open_positions: number;
    max_daily_loss_percent: number;
    allowed_symbols: string[];
  };
}

/** MT5 demo account card. Hidden for anyone who isn't the MT5 owner (API answers 403). */
const Mt5Panel: React.FC = () => {
  const [status, setStatus] = useState<Mt5Status | null>(null);
  const [hidden, setHidden] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [closing, setClosing] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await mt5.status();
      setStatus(res.data);
    } catch (err: any) {
      if (err.response?.status === 403) setHidden(true);
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load]);

  const closeAll = async () => {
    setClosing(true);
    try {
      const res = await mt5.closeAll();
      const { closed, errors } = res.data;
      if (errors?.length) toast.error(`Closed ${closed.length}, failed: ${errors.join('; ')}`);
      else toast.success(`Closed ${closed.length} MT5 position(s)`);
      load();
    } catch (err: any) {
      toast.error(err.response?.data?.detail || 'Close all failed');
    } finally {
      setClosing(false);
      setConfirming(false);
    }
  };

  if (hidden || !status) return null;

  const money = (n: number) =>
    `${status.account?.currency ?? ''} ${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const positions = status.positions ?? [];

  return (
    <div className="glass p-6 border-trade-green/30">
      <div className="flex flex-col sm:flex-row justify-between items-start gap-4 mb-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-primary flex items-center justify-center">
            <MonitorSmartphone className="w-5 h-5 text-white" />
          </div>
          <div>
            <h2 className="text-lg font-bold text-text-primary">MT5 Demo Account</h2>
            <p className="text-text-tertiary text-xs font-mono">
              {status.connected && status.account
                ? `${status.account.login} · ${status.account.server} · ${status.account.trade_mode}` +
                  (status.account.auto_login ? ' · auto-login (.env)' : '')
                : 'Not connected'}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className={`badge ${status.limits.live_trading_enabled ? 'badge-green' : 'badge-blue'}`}>
            {status.limits.live_trading_enabled ? 'Live orders ON' : 'Live orders OFF'}
          </span>
          <button onClick={load} className="btn-ghost text-xs">
            <RefreshCw className="w-3 h-3" /> Refresh
          </button>
        </div>
      </div>

      {!status.connected ? (
        <p className="text-trade-red text-sm">{status.error || 'MT5 is not reachable. Is MetaTrader 5 open and logged in?'}</p>
      ) : (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-4">
            <div className="bg-trade-bg/50 rounded-lg p-4">
              <p className="text-text-tertiary text-xs uppercase tracking-wider mb-1">Balance</p>
              <p className="text-text-primary text-xl font-bold font-mono">{money(status.account!.balance)}</p>
            </div>
            <div className="bg-trade-bg/50 rounded-lg p-4">
              <p className="text-text-tertiary text-xs uppercase tracking-wider mb-1">Equity</p>
              <p className="text-text-primary text-xl font-bold font-mono">{money(status.account!.equity)}</p>
            </div>
            <div className="bg-trade-bg/50 rounded-lg p-4">
              <p className="text-text-tertiary text-xs uppercase tracking-wider mb-1">Limits</p>
              <p className="text-text-secondary text-xs font-mono">
                ≤ {status.limits.max_lot_size} lots · ≤ {status.limits.max_open_positions} positions ·
                stop at -{status.limits.max_daily_loss_percent}%/day
              </p>
              <p className="text-text-tertiary text-xs font-mono mt-1">{status.limits.allowed_symbols.join(', ')}</p>
            </div>
          </div>

          <h3 className="text-text-secondary text-sm font-medium mb-2">TradeForge positions in MT5</h3>
          {positions.length === 0 ? (
            <p className="text-text-tertiary text-sm mb-4">No open TradeForge positions.</p>
          ) : (
            <div className="overflow-x-auto mb-4">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-text-tertiary text-xs uppercase">
                    <th className="text-left py-1">Ticket</th>
                    <th className="text-left py-1">Symbol</th>
                    <th className="text-left py-1">Side</th>
                    <th className="text-right py-1">Lots</th>
                    <th className="text-right py-1">Entry</th>
                    <th className="text-right py-1">SL</th>
                    <th className="text-right py-1">TP</th>
                    <th className="text-right py-1">P&L</th>
                  </tr>
                </thead>
                <tbody>
                  {positions.map((p) => (
                    <tr key={p.ticket} className="border-t border-trade-border font-mono">
                      <td className="py-1 text-text-tertiary">{p.ticket}</td>
                      <td className="py-1 text-text-primary">{p.symbol}</td>
                      <td className={`py-1 ${p.action === 'BUY' ? 'text-trade-green' : 'text-trade-red'}`}>{p.action}</td>
                      <td className="py-1 text-right">{p.lots}</td>
                      <td className="py-1 text-right">{p.entry_price}</td>
                      <td className="py-1 text-right">{p.stop_loss ?? '—'}</td>
                      <td className="py-1 text-right">{p.take_profit ?? '—'}</td>
                      <td className={`py-1 text-right ${p.profit >= 0 ? 'text-trade-green' : 'text-trade-red'}`}>{money(p.profit)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {positions.length > 0 && (
            confirming ? (
              <div className="flex items-center gap-3">
                <span className="text-text-secondary text-sm">Close all {positions.length} TradeForge position(s) at market?</span>
                <button onClick={closeAll} disabled={closing} className="btn-ghost text-xs text-trade-red">
                  {closing ? 'Closing…' : 'Yes, close all'}
                </button>
                <button onClick={() => setConfirming(false)} className="btn-ghost text-xs">Cancel</button>
              </div>
            ) : (
              <button onClick={() => setConfirming(true)} className="btn-ghost text-xs text-trade-red">
                <OctagonX className="w-3 h-3" /> Close all MT5 trades
              </button>
            )
          )}
        </>
      )}
    </div>
  );
};

export default Mt5Panel;
