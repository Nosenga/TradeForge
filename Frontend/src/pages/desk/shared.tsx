import React from 'react';

// ------------------------------------------------------------------ shapes from /api/v1/desk

export interface Day {
  status: 'OK' | 'GOAL' | 'GOAL_OPEN' | 'LIMIT' | 'MAX_TRADES';
  text: string; can_trade: boolean; banked: number; floating: number; total: number; goal: number | null; limit: number;
  risk: number; left_to_goal: number | null; left_to_limit: number; taken: number; open: number;
  balance: number; counted_open: number; challenge: Challenge | null; challenge_note: string | null;
  goal_note: string | null; goal_check: { level: 'ok' | 'low' | 'high'; text: string } | null;
}
export interface Challenge {
  firm: string; currency: string; size: number; fee: number; phase: number; phase_name: string; status: 'OPEN' | 'PASSED' | 'PAYOUT' | 'BROKEN'; text: string;
  balance: number; equity: number; profit: number; target: number | null; target_percent: number | null; payout: number | null;
  day: { profit: number; limit: number; room: number; ends: string }; total: { limit: number; room: number; floor: number };
  good_days: number; good_days_needed: number; good_day: number; trades: number; open: number; started: string;
  history: { phase: string; result: string; profit: number; trades: number; from: string; to: string }[];
}
export interface Settings { goal: number; goal_currency: string; risk_percent: number; loss_percent: number; max_trades: number; range_alerts: boolean; range_alerts_1h: boolean; flow_alerts: boolean; learn_acts: boolean }
export interface Alerts { on: boolean; error: string | null; log: { at: string; title: string; result: string; formed: number | null }[] }
export interface FlowNote { verdict: 'agrees' | 'against' | 'unclear'; why: string; real: boolean }
export interface Setup { side: 'BUY' | 'SELL'; flow?: FlowNote | null; entry: number; sl: number; mid: number; target: number; at: number; done: boolean }
export interface Range {
  hours: number; state: 'WAIT' | 'NO_TRADE' | 'SWEEPING' | 'FORMING'; side: 'BUY' | 'SELL' | null; high: number; low: number;
  price: number; closes_in: number; setup: Setup | null; flow?: FlowNote | null;
}
export interface Today {
  sessions: { name: string; open: boolean; opens: string; closes: string }[];
  news: { ok: boolean; events: { title: string; currency: string; time: string }[] };
  symbols: string[]; alerts?: Alerts; connected: boolean; error?: string; settings: Settings; day?: Day;
  account?: { login: number; currency: string; trade_mode: string; balance: number };
  btc_trend?: { above: boolean; close: number; average: number } | null;
  learned?: Pick<Learned, 'counted' | 'lessons'> | null;
  ranges?: { symbol: string; note: string | null; ranges: Range[] }[];
}
export interface LotPlan {
  lots: number; loss: number; percent: number; too_big: boolean; entry: number; currency: string; over_limit: boolean;
  targets: { r: number; price: number; lots: number; profit: number }[]; full_profit: number; not_split: boolean;
  learned?: { halved: boolean; loses: string[]; works: string[] }; warning: string | null; goal_price: number | null; goal_r: number | null; day: Day; news_block: string | null;
}
export interface Lesson {
  key: string; name: string; fact: boolean; trades: number; mt5: number; replay: number; avg_r: number; mt5_r: number | null; win: number;
  status: 'watching' | 'loses' | 'works'; why: string | null; needs: number | null;
}
export interface Learned { lessons: Lesson[]; counted: { mt5: number; replay: number }; no_stop: number; played_twice: number; first_at: number; silent: number }
export interface Group { name: string; trades: number; win: number; profit: number; avg_r: number | null }
export interface Trade {
  ids: number[]; symbol: string; side: string; lots: number; parts: number; entry: number; exit: number | null; opened: string;
  closed: string | null; profit: number; r: number | null; setup: string | null; flow: string | null; followed_plan: boolean | null;
  note: string | null; habits?: Record<string, string>;
}
export interface Journal {
  note: string | null; setups: string[]; flow: string[]; trades: Trade[];
  stats: {
    closed: number; profit: number; win: number | null; avg_r: number | null; no_stop: number; extra_trades: number; extra_profit: number;
    by_setup: Group[]; range_by_flow: Group[]; by_symbol: Group[]; by_time: Group[]; by_plan: Group[];
  };
}
export interface LabStats { n: number; avg: number; t: number; win: number }
export interface LabTest {
  recipe: string; symbol: string; verdict: 'PASS' | 'CLOSE' | 'FAIL'; why: string[]; exam: LabStats; windows: LabStats[];
  older: (LabStats & { from: string }) | null; days_per_trade: number | null;
}
export interface Finder { ai: string[]; note: string | null; last: string | null; log: { at: string; title: string; url: string; result: string }[] }
export interface Lab {
  updated: string | null; exams: number; pass_mark: number; running: boolean; job: 'test' | 'find' | 'read' | null; failed: boolean; tests: LabTest[];
  frozen: { recipe: string; symbol: string; status: string; from?: string | null; weight?: number; forward: LabStats }[];
  recipes: Record<string, { name: string; about: string; source: string; url: string | null; kind: 'built_in' | 'web' | 'mix'; missing: string[] }>;
  finder: Finder;
}

export const NAMES: Record<string, string> = { XAUUSD: 'Gold', XAGUSD: 'Silver', BTCUSD: 'Bitcoin', USA100: 'NAS100', '#BTCUSD': 'Bitcoin' };
export const nice = (s: string) => NAMES[s] ?? s;
export const num = (n: number, d = 2) => n.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
export const price = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 5 });
// Market prices always show the same decimals, so they don't jump around while they move.
const DECIMALS: Record<string, number> = { XAUUSD: 2, XAGUSD: 3, BTCUSD: 2, USA100: 2, USDJPY: 3 };
export const quote = (symbol: string, n: number) => num(n, DECIMALS[symbol] ?? 2);
export const signed = (n: number) => `${n > 0 ? '+' : n < 0 ? '-' : ''}${num(Math.abs(n))}`;
export const tone = (n: number | null) => (n === null || n === 0 ? 'text-text-secondary' : n > 0 ? 'text-trade-green' : 'text-trade-red');
export const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
export const when = (iso: string) => {
  const d = new Date(iso);
  return d.toDateString() === new Date().toDateString() ? clock(iso) : `${d.toLocaleDateString([], { weekday: 'short' })} ${clock(iso)}`;
};
// The API sends journal times in UTC without a zone.
export const local = (utc: string) => new Date(utc.endsWith('Z') ? utc : `${utc}Z`);
export const problem = (err: any, fallback: string) => {
  const d = err?.response?.data?.detail;
  if (err?.code === 'ECONNABORTED') return 'This took longer than 30 seconds, so it was stopped. MT5 or your internet may be slow right now.';
  return typeof d === 'string' ? d : fallback;
};

export const Card: React.FC<{ title: string; icon: React.ElementType; right?: React.ReactNode; children: React.ReactNode; className?: string }> = (
  { title, icon: Icon, right, children, className = '' }) => (
  <section className={`glass p-5 sm:p-6 min-w-0 hover:border-trade-blue/30 transition-colors ${className}`}>
    <div className="flex items-center justify-between gap-3 mb-4">
      <h2 className="text-base font-bold text-text-primary flex items-center gap-2"><span className="w-7 h-7 rounded-lg bg-trade-blue/10 text-trade-blue flex items-center justify-center shrink-0"><Icon className="w-4 h-4" /></span>{title}</h2>
      {right}
    </div>
    {children}
  </section>
);

/** "2h 5m" or "4m" */
export const away = (seconds: number) => {
  const m = Math.max(0, Math.ceil(seconds / 60));
  return m >= 1440 ? `${Math.floor(m / 1440)}d ${Math.floor((m % 1440) / 60)}h` : m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`;
};
