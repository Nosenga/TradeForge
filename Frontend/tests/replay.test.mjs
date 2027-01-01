// Run in the Frontend folder:  node --test tests/replay.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';
import * as e from '../src/pages/replay/engine.ts';

const S = (t, o, h, l, c, spread = 1, ahead = 2) => [t, o, h, l, c, spread, ahead];
const now = S(0, 100, 100, 100, 100);
const order = (side, x = {}) => ({ id: 'a', side, level: null, stop: side === 'BUY' ? 90 : 110, target: null, risk: 100, setup: null, ...x });
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} is not ${b}`);

test('a buy pays the spread going in, a sell going out, both pay slippage', () => {
  near(e.place(order('BUY'), now, 0.5).entry, 101.5);
  const t = e.place(order('SELL'), now, 0.5);
  near(t.entry, 99.5);
  near(e.openR(t, now, 0.5), -(101.5 - 99.5) / 10.5);
});
test('the stop counts when one candle touches both', () => {
  const t = e.advance(e.place(order('BUY', { target: 105 }), now, 0), S(300, 100, 120, 80, 110), 0.5);
  assert.equal(t.why, 'stop'); near(t.exit, 89.5); near(t.r, -11.5 / 11);
});
test('a target pays exactly the target', () => {
  const t = e.advance(e.place(order('BUY', { target: 112 }), now, 0), S(300, 100, 112, 99, 105), 0.5);
  assert.equal(t.why, 'target'); near(t.r, 1);
});
test('the target and stop of a sell are judged on the buy price', () => {
  const t = e.place(order('SELL', { target: 90 }), now, 0);
  assert.equal(e.advance(t, S(300, 100, 100, 89.5, 95), 0).status, 'OPEN');
  assert.equal(e.advance(t, S(300, 100, 100, 89, 95), 0).why, 'target');
  assert.equal(e.advance(t, S(300, 100, 109, 95, 95), 0).why, 'stop');
});
test('a gap over the stop costs more than 1R', () => {
  const t = e.advance(e.place(order('BUY'), now, 0), S(300, 80, 85, 79, 84), 0);
  near(t.exit, 80); assert.ok(t.r < -1.8);
});
test('waiting orders fill at their price, and not before', () => {
  const buy = e.place(order('BUY', { level: 95 }), now, 0.5);
  assert.equal(buy.kind, 'LIMIT');
  assert.equal(e.advance(buy, S(300, 100, 101, 94.5, 99), 0.5).status, 'WAITING');      // the buy price only reached 95.5
  const filled = e.advance(buy, S(300, 100, 101, 94, 99), 0.5);
  assert.equal(filled.status, 'OPEN'); near(filled.entry, 95);
  const up = e.place(order('BUY', { level: 105, target: 106 }), now, 0.5);
  assert.equal(up.kind, 'STOP');
  const in_ = e.advance(up, S(300, 100, 110, 99, 108), 0.5);
  near(in_.entry, 105.5); assert.equal(in_.status, 'OPEN');                              // the target waits for the next step
  assert.equal(e.advance(up, S(300, 100, 110, 89, 108), 0.5).why, 'stop');
  assert.equal(e.place(order('SELL', { level: 105 }), now, 0).kind, 'LIMIT');
  near(e.advance(e.place(order('SELL', { level: 95, stop: 105 }), now, 0.5), S(300, 93, 94, 92, 93), 0.5).entry, 92.5);
  assert.equal(e.advance(buy, S(300, 85, 86, 80, 84), 0.5).status, 'CANCELLED');
});
test('half out, the rest stopped at the entry', () => {
  let t = e.place(order('BUY'), now, 0);                                                 // risk 11
  t = e.closeHalf(t, S(300, 100, 113, 100, 112), 0);
  near(t.banked, 0.5);
  t = e.advance({ ...t, stop: 101 }, S(600, 112, 112, 100, 100), 0);
  near(t.r, 0.5); assert.equal(t.left, 0);
});
test('a stop on the wrong side is refused', () => {
  assert.match(e.wrong('BUY', 100, 101, null), /below/); assert.match(e.wrong('SELL', 100, 101, 102), /below/);
  assert.match(e.wrong('BUY', 100, null, null), /stop/); assert.equal(e.wrong('SELL', 100, 101, 98), null);
});
test('a 4h candle grows on HFM\'s clock and only ends by the clock', () => {
  const list = [], at = 1767312000;                                                      // 2 Jan 2026 00:00 UTC, 02:00 at HFM
  for (let i = 0; i < 48; i++) e.grow(list, S(at + i * 300, 1, 2 + i, 0, 1), 240);
  assert.deepEqual(list.map((c) => c[0]), [at - 7200, at + 7200]);
  assert.equal(list[0][2], 2 + 23);
  assert.equal(e.ends(S(at + 23 * 300, 1, 1, 1, 1), 5, 240), true);
  assert.equal(e.ends(S(at + 22 * 300, 1, 1, 1, 1), 5, 240), false);
});
test('time never runs backwards when the clocks change', () => {
  const list = [], at = Date.UTC(2026, 2, 8, 6) / 1000;
  for (let i = 0; i < 48; i++) e.grow(list, S(at + i * 300, 1, 1, 1, 1, 0, i < 12 ? 2 : 3), 240);
  assert.ok(list.every((c, i) => !i || c[0] > list[i - 1][0]));
});
test('Candle Range: one side swept and closed back inside', () => {
  const c1 = [0, 5, 10, 0, 5];
  assert.deepEqual(e.rangeSetup([c1, [1, 5, 12, 4, 8]], 1), { side: 'SELL', stop: 13, mid: 5, target: 0, high: 10, low: 0, at: 1 });
  assert.equal(e.rangeSetup([c1, [1, 5, 12, -1, 8]], 1), null);
  assert.equal(e.rangeSetup([c1, [1, 5, 12, 4, 11]], 1), null);
  assert.equal(e.rangeSetup([c1, [1, 5, 9, -1, 5]], 1).side, 'BUY');
});
test('results', () => {
  const r = e.results([2, -1, -1, 2].map((x, i) => ({ status: 'CLOSED', r: x, closed: i })));
  assert.equal(r.total, 2); assert.equal(r.won, 50); assert.equal(r.fall, 2); assert.equal(r.factor, 2); near(r.needed, 100 / 3);
  assert.equal(e.results([]).factor, null);
});
