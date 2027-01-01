import type { Candle, PracticeTrade, Step } from './engine';

export interface Replay {
  id: string; symbol: string; base: 5 | 15; start: number; at: number; hide_date: boolean; balance: number; risk_percent: number;
  made: string; finished: boolean; note: string; trades: PracticeTrade[];
}
export interface Market { symbol: string; from: number | null; to: number | null; fine_from: number | null }
export interface Overview { loading: boolean; markets: Market[]; sessions: Replay[] }
export interface Loaded { history: Record<string, Candle[]>; now: Step | null; ahead: Step[]; more: boolean; digits: number; slip: number }

export const SETUPS = ['Candle Range', 'Order flow', 'London breakout', 'Other'];       // the same names as in the real journal
export const drawingsOf = (id: string) => `replay-${id}`;

/** A moment in your own time. With the date hidden only the weekday is left. */
export const moment = (t: number, hide: boolean) => new Date(t * 1000).toLocaleString([], hide
  ? { weekday: 'short', hour: '2-digit', minute: '2-digit' } : { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });

export const money = (r: PracticeTrade) => (r.r ?? 0) * r.risk;
