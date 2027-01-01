// The rules of the Replay page without the screen: candles that grow step by step, and practice trades filled the way HFM fills them.
// Nothing in here is imported from elsewhere, so tests/replay.test.mjs can run it with plain Node.

export type Step = [t: number, o: number, h: number, l: number, c: number, spread: number, ahead: number];   // ahead: hours HFM's clock is ahead of UTC
export type Candle = [t: number, o: number, h: number, l: number, c: number];
export type Side = 'BUY' | 'SELL';
export interface PracticeTrade {
  id: string; side: Side; status: 'WAITING' | 'OPEN' | 'CLOSED' | 'CANCELLED'; kind: 'MARKET' | 'LIMIT' | 'STOP'; level: number | null; entry: number | null;
  stop: number; first_stop: number; target: number | null; placed: number; opened: number | null; closed: number | null; exit: number | null;
  why: 'target' | 'stop' | 'hand' | null; left: number; banked: number; r: number | null; risk: number;
  setup: string | null; followed_plan: boolean | null; note: string;
}

// ------------------------------------------------------------------ candles

/** When the candle that holds this step began. The backend does the same in build() of replay.py, so change both together. */
export const bucket = (t: number, ahead: number, minutes: number) => {
  const off = ahead * 3600, start = Math.floor((t + off) / (minutes * 60)) * minutes * 60;
  return minutes === 1440 ? start : start - off;                       // a daily candle carries its date, not a clock time
};

/** Put the next step into the list: the newest candle grows, or a new one starts. Changes `list`. */
export const grow = (list: Candle[], s: Step, minutes: number) => {
  const t = bucket(s[0], s[6], minutes), last = list[list.length - 1];
  if (last && t <= last[0]) list[list.length - 1] = [last[0], last[1], Math.max(last[2], s[2]), Math.min(last[3], s[3]), s[4]];
  else list.push([t, s[1], s[2], s[3], s[4]]);
};

/** Is this step the last one of its bigger candle? Goes by the clock only, never by the next price. */
export const ends = (s: Step, base: number, minutes: number) => bucket(s[0] + base * 60, s[6], minutes) !== bucket(s[0], s[6], minutes);

// ------------------------------------------------------------------ trades. Chart prices are bids: a buy pays the spread going in, a sell going out.

const way = (side: Side) => (side === 'BUY' ? 1 : -1);
export const buyPrice = (s: Step) => s[4] + s[5];

/** What an order at market would get right now. */
export const marketEntry = (side: Side, s: Step, slip: number) => (side === 'BUY' ? buyPrice(s) : s[4]) + way(side) * slip;
/** What closing right now would get. */
export const marketExit = (side: Side, s: Step, slip: number) => (side === 'BUY' ? s[4] : buyPrice(s)) - way(side) * slip;

export const kindOf = (side: Side, level: number, s: Step): 'LIMIT' | 'STOP' => (side === 'BUY' ? level < buyPrice(s) : level > s[4]) ? 'LIMIT' : 'STOP';

/** What is wrong with this order, in words, or null. */
export const wrong = (side: Side, entry: number, stop: number | null, target: number | null) => {
  const d = way(side);
  if (stop === null) return 'Set a stop. Without one there is no R to learn from.';
  if (d * (entry - stop) <= 0) return `The stop of a ${side.toLowerCase()} goes ${d > 0 ? 'below' : 'above'} the entry.`;
  if (target !== null && d * (target - entry) <= 0) return `The target of a ${side.toLowerCase()} goes ${d > 0 ? 'above' : 'below'} the entry.`;
  return null;
};

export const place = (o: { id: string; side: Side; level: number | null; stop: number; target: number | null; risk: number; setup: string | null }, s: Step, slip: number): PracticeTrade => {
  const now = s[0], market = o.level === null;
  return { id: o.id, side: o.side, status: market ? 'OPEN' : 'WAITING', kind: market ? 'MARKET' : kindOf(o.side, o.level!, s), level: o.level,
    entry: market ? marketEntry(o.side, s, slip) : null, stop: o.stop, first_stop: o.stop, target: o.target, placed: now, opened: market ? now : null, closed: null,
    exit: null, why: null, left: 1, banked: 0, r: null, risk: o.risk, setup: o.setup, followed_plan: null, note: '' };
};

/** The result in R of the part that is still open, if it left at this price. */
const partR = (t: PracticeTrade, price: number) => way(t.side) * (price - t.entry!) / Math.abs(t.entry! - t.first_stop);
export const leave = (t: PracticeTrade, price: number, why: PracticeTrade['why'], at: number): PracticeTrade =>
  ({ ...t, status: 'CLOSED', exit: price, why, closed: at, r: t.banked + t.left * partR(t, price), left: 0 });
export const closeHalf = (t: PracticeTrade, s: Step, slip: number): PracticeTrade =>
  ({ ...t, banked: t.banked + t.left / 2 * partR(t, marketExit(t.side, s, slip)), left: t.left / 2 });
export const openR = (t: PracticeTrade, s: Step, slip: number) => t.banked + t.left * partR(t, marketExit(t.side, s, slip));

/**
 * One step further. If a candle touches the stop and the target, the stop counts: the candle doesn't say which came first.
 * In the step where a waiting order fills, the target can't be hit yet for the same reason, but the stop can.
 */
export const advance = (t: PracticeTrade, s: Step, slip: number): PracticeTrade => {
  const d = way(t.side), [at, o, h, l, , spread] = s;
  let just = false;
  if (t.status === 'WAITING') {
    const add = d > 0 ? spread : 0, level = t.level!, first = o + add;
    const below = t.kind === (d > 0 ? 'LIMIT' : 'STOP');                // the price has to come down to it
    if (below ? l + add > level : h + add < level) return t;
    const price = below ? Math.min(first, level) : Math.max(first, level);
    const entry = t.kind === 'LIMIT' ? price : price + d * slip;
    if (d * (entry - t.first_stop) <= 0) return { ...t, status: 'CANCELLED', closed: at };     // jumped over the entry and the stop at once
    t = { ...t, status: 'OPEN', entry, opened: at };
    just = true;
  }
  if (t.status !== 'OPEN') return t;
  const add = d > 0 ? 0 : spread, open = o + add, worst = (d > 0 ? l : h) + add, best = (d > 0 ? h : l) + add;
  if (!just && d * (open - t.stop) <= 0) return leave(t, open - d * slip, 'stop', at);
  if (d * (worst - t.stop) <= 0) return leave(t, t.stop - d * slip, 'stop', at);
  if (!just && t.target !== null && d * (best - t.target) >= 0) return leave(t, t.target, 'target', at);
  return t;
};

// ------------------------------------------------------------------ Candle Range, the rules of lab/candle_range.py

export interface RangeSetup { side: Side; stop: number; mid: number; target: number; high: number; low: number; at: number }

/** Average true range (Wilder) of the last candle. */
export const atr = (list: Candle[], n = 14) => {
  const part = list.slice(-200);
  let a = 0;
  part.forEach((c, i) => {
    const before = i ? part[i - 1][4] : c[1], tr = Math.max(c[2] - c[3], Math.abs(c[2] - before), Math.abs(c[3] - before));
    a = i ? a + (tr - a) / n : tr;
  });
  return a;
};

/** `closed`: finished candles only. The newest one swept ONE side of the one before it and closed back inside. */
export const rangeSetup = (closed: Candle[], pad: number): RangeSetup | null => {
  const c1 = closed[closed.length - 2], c2 = closed[closed.length - 1];
  if (!c1 || !c2) return null;
  const [, , high, low] = c1, up = c2[2] > high, down = c2[3] < low;
  if (up === down || c2[4] <= low || c2[4] >= high) return null;
  return { side: up ? 'SELL' : 'BUY', stop: up ? c2[2] + pad : c2[3] - pad, mid: (high + low) / 2, target: up ? low : high, high, low, at: c2[0] };
};

// ------------------------------------------------------------------ results

export const done = (list: PracticeTrade[]) => list.filter((t) => t.status === 'CLOSED' && t.r !== null);

export const results = (list: PracticeTrade[]) => {
  const rs = done(list).sort((a, b) => a.closed! - b.closed!).map((t) => t.r!), n = rs.length;
  const wins = rs.filter((r) => r > 0), losses = rs.filter((r) => r <= 0), sum = (x: number[]) => x.reduce((a, b) => a + b, 0);
  let total = 0, top = 0, fall = 0;
  for (const r of rs) { total += r; top = Math.max(top, total); fall = Math.max(fall, top - total); }
  const avg = n ? total / n : 0, sd = n > 1 ? Math.sqrt(sum(rs.map((r) => (r - avg) ** 2)) / (n - 1)) : 0;
  const win = wins.length ? sum(wins) / wins.length : 0, loss = losses.length ? -sum(losses) / losses.length : 0;
  return { n, total, avg, fall, won: n ? wins.length / n * 100 : 0, win, loss, factor: loss ? sum(wins) / -sum(losses) : null,
    needed: win && loss ? loss / (win + loss) * 100 : null, t: sd ? avg / (sd / Math.sqrt(n)) : 0 };
};
