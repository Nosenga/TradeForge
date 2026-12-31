import React, { useEffect, useRef } from 'react';
import { calm } from './life';

// The moving market behind every page, as in CryptoForge, ScalpForge and SignalForge. TradeForge's back layer is blue and purple.
// The candles are SIMULATED decoration: no price labels, so they can't be mistaken for a real chart.

interface Candle { o: number; h: number; l: number; c: number }
const STEP = 11, WIDE = 40;

const ForgeBackdrop: React.FC = () => {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const el = canvas.current!, x = el.getContext('2d')!, still = calm();
    let W = 0, H = 0, id = 0, last = 0, shift = 0, wideShift = 0, low = 0, high = 0;
    const front: Candle[] = [], back: Candle[] = [];
    const next = (from: number, size: number, floor = -Infinity, roof = Infinity): Candle => {
      const c = Math.min(roof, Math.max(floor, from + (Math.random() - 0.49) * size));
      return { o: from, c, h: Math.max(from, c) + Math.random() * size * 0.4, l: Math.min(from, c) - Math.random() * size * 0.4 };
    };
    const fill = () => {
      while (front.length < W / STEP + 4) front.push(next(front.at(-1)?.c ?? 1000, 6));
      while (back.length < W / WIDE + 3) back.push(next(back.at(-1)?.c ?? 100, 14, 70, 130));
    };
    const candle = (at: number, k: Candle, y: (v: number) => number, w: number, color: string) => {
      x.fillStyle = color;
      x.fillRect(at - 0.5, y(k.h), 1, y(k.l) - y(k.h));
      x.fillRect(at - w / 2, y(Math.max(k.o, k.c)), w, Math.max(1, Math.abs(y(k.o) - y(k.c))));
    };
    const draw = () => {
      x.clearRect(0, 0, W, H);
      x.globalAlpha = 0.07;
      back.forEach((k, i) => candle(i * WIDE - wideShift, k, (v) => H * (0.85 - ((v - 60) / 90) * 0.7), 26, k.c >= k.o ? '#3b82f6' : '#8b5cf6'));
      const a = Math.min(...front.map((k) => k.l)), b = Math.max(...front.map((k) => k.h));
      low = low ? low + (a - low) * 0.06 : a;
      high = high ? high + (b - high) * 0.06 : b;
      x.globalAlpha = 0.17;
      front.forEach((k, i) => candle(i * STEP - shift, k, (v) => H * (0.88 - ((v - low) / (high - low || 1)) * 0.74), 7, k.c >= k.o ? '#00e676' : '#ff3d57'));
    };
    const size = () => {
      const d = Math.min(devicePixelRatio || 1, 2);
      W = innerWidth; H = innerHeight;
      el.width = W * d; el.height = H * d;
      x.setTransform(d, 0, 0, d, 0, 0);
      fill(); draw();
    };
    // About 30 pictures a second is smooth enough for a slow background and leaves the PC to MT5.
    const loop = (t: number) => {
      id = requestAnimationFrame(loop);
      if (t - last < 33 || document.body.classList.contains('tf-still')) return;
      const dt = Math.min(0.1, (t - last) / 1000);
      last = t;
      shift += (STEP * dt) / 3;
      wideShift += 3 * dt;
      if (shift >= STEP) { shift -= STEP; front.shift(); }
      if (wideShift >= WIDE) { wideShift -= WIDE; back.shift(); }
      const k = front.at(-1)!;
      k.c += (Math.random() - 0.5) * 0.6; k.h = Math.max(k.h, k.c); k.l = Math.min(k.l, k.c);
      fill(); draw();
    };
    size();
    addEventListener('resize', size);
    if (!still) id = requestAnimationFrame(loop);
    return () => { cancelAnimationFrame(id); removeEventListener('resize', size); };
  }, []);
  return (
    <div className="tf-backdrop" aria-hidden="true">
      <i /><i /><i /><u><b /></u><s />
      <canvas ref={canvas} />
    </div>
  );
};

export default ForgeBackdrop;
