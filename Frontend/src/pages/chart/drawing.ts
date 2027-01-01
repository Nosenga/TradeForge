// The drawing tools without the screen: shapes, how they are kept, and where a moment sits between the candles.

export type Kind = 'trend' | 'path' | 'channel' | 'level' | 'ray' | 'vertical' | 'ruler' | 'note' | 'zone' | 'fib' | 'buy' | 'sell';
export interface Point { t: number; p: number }                       // UTC seconds and price, so a drawing fits every timeframe
export interface Drawing { id: string; kind: Kind; a: Point; b: Point; stop?: number; target?: number; color?: string; via?: Point[]; middle?: boolean; gap?: number; text?: string }
// via: a path's points between a and b. gap: how far a channel's second line is from the first, in price.

export const FIB = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
export const isTrade = (k: Kind) => k === 'buy' || k === 'sell';

const KEY = 'tf-drawings', MOST = 200;
const KINDS: Kind[] = ['trend', 'path', 'channel', 'level', 'ray', 'vertical', 'ruler', 'note', 'zone', 'fib', 'buy', 'sell'];
const number = (x: unknown) => typeof x === 'number' && Number.isFinite(x);
const point = (x: any) => !!x && number(x.t) && number(x.p);
const good = (d: any): d is Drawing => !!d && typeof d.id === 'string' && KINDS.includes(d.kind) && point(d.a) && point(d.b) && (d.via === undefined || (Array.isArray(d.via) && d.via.every(point))) && (d.kind !== 'channel' || number(d.gap)) && (d.text === undefined || typeof d.text === 'string') && (!isTrade(d.kind) || (number(d.stop) && number(d.target)));

const all = (): Record<string, unknown> => {
  try { const x = JSON.parse(localStorage.getItem(KEY) || '{}'); return x && typeof x === 'object' ? x : {}; } catch { return {}; }
};
export const load = (symbol: string): Drawing[] => {
  const x = all()[symbol];
  return Array.isArray(x) ? x.filter(good) : [];
};
export const save = (symbol: string, list: Drawing[]) => {
  try { localStorage.setItem(KEY, JSON.stringify({ ...all(), [symbol]: list.slice(-MOST) })); return true; } catch { return false; }
};

/** Throw away everything kept in one place, name included. */
export const forget = (place: string) => {
  const { [place]: _, ...rest } = all();
  try { localStorage.setItem(KEY, JSON.stringify(rest)); } catch { /* nothing to lose */ }
};

/** The place of a moment on the time axis, counted in candles. Before the first and after the last candle it goes on at the usual step. */
export const toIndex = (times: number[], step: number, t: number) => {
  const n = times.length;
  if (t <= times[0]) return (t - times[0]) / step;
  if (t >= times[n - 1]) return n - 1 + (t - times[n - 1]) / step;
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (times[m] <= t) lo = m; else hi = m; }
  return lo + Math.min(1, (t - times[lo]) / (times[hi] - times[lo]));
};
export const toTime = (times: number[], step: number, i: number) => {
  const n = times.length;
  if (i <= 0) return times[0] + i * step;
  if (i >= n - 1) return times[n - 1] + (i - n + 1) * step;
  const k = Math.floor(i);
  return times[k] + (i - k) * (times[k + 1] - times[k]);
};

/** A length of time in words: 3d 4h, 2h 15m, 45m. */
export const span = (seconds: number) => {
  const m = Math.round(Math.abs(seconds) / 60), d = Math.floor(m / 1440), h = Math.floor(m / 60) % 24, r = m % 60;
  return [d && `${d}d`, h && `${h}h`, !d && r && `${r}m`].filter(Boolean).join(' ') || '0m';
};

/** Reward divided by risk. A stop on the wrong side of the entry gives null. */
export const reward = (d: Drawing) => {
  const side = d.kind === 'buy' ? 1 : -1, risk = side * (d.a.p - d.stop!), gain = side * (d.target! - d.a.p);
  return risk > 0 ? gain / risk : null;
};

/** The same drawing after a drag: `part` is a corner, or 'all' for the whole shape. */
export const moved = (d: Drawing, part: string, to: Point, by: { p: number; shift: (t: number) => number }): Drawing => {
  if (part === 'all') {
    const go = (x: Point) => ({ t: by.shift(x.t), p: x.p + by.p });
    return { ...d, a: go(d.a), b: go(d.b), ...(d.via ? { via: d.via.map(go) } : {}), ...(isTrade(d.kind) ? { stop: d.stop! + by.p, target: d.target! + by.p } : {}) };
  }
  if (part.startsWith('via')) return { ...d, via: d.via?.map((x, i) => (i === Number(part.slice(3)) ? to : x)) };
  if (!isTrade(d.kind)) return { ...d, [part]: to };
  const side = d.kind === 'buy' ? 1 : -1;
  if (part === 'stop') return side * (d.a.p - to.p) > 0 ? { ...d, stop: to.p } : d;                    // the stop stays on the losing side
  if (part === 'target') return side * (to.p - d.a.p) > 0 ? { ...d, target: to.p } : d;
  if (part === 'b') return to.t > d.a.t ? { ...d, b: { ...d.b, t: to.t } } : d;
  return side * (to.p - d.stop!) > 0 && side * (d.target! - to.p) > 0 && to.t < d.b.t ? { ...d, a: to } : d;
};
