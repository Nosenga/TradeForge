import React, { useEffect, useRef, useState } from 'react';

// The moving parts shared by the TradeForge pages. No libraries. Everything stands still for people who ask for less motion.

export const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** The time now, updated every `ms`. */
export const useNow = (ms = 1000) => {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
};

/** Run `job` now and again `ms` after it finished. Never two at once, not while the page is hidden, and straight away when you
 *  come back to it. Returns the function that stops it. `job` gets a check that says if its answer is still wanted. */
export const every = (job: (wanted: () => boolean) => Promise<unknown>, ms: number) => {
  let stop = false, busy = false, t = 0, last = 0;
  const run = async () => {
    clearTimeout(t);
    if (stop || busy) return;
    if (!document.hidden) {
      busy = true;
      try { await job(() => !stop); } catch { /* the job says itself what went wrong */ }
      busy = false;
      last = Date.now();
    }
    if (!stop) { clearTimeout(t); t = window.setTimeout(run, ms); }
  };
  const back = () => { if (!document.hidden && Date.now() - last > Math.min(ms, 5000)) run(); };
  document.addEventListener('visibilitychange', back);
  run();
  return () => { stop = true; clearTimeout(t); document.removeEventListener('visibilitychange', back); };
};

/** A number that counts to its new value, and flashes green or red when `flash` is set. */
export const Num: React.FC<{ value: number; show: (n: number) => string; className?: string; flash?: boolean }> = ({ value, show, className = '', flash }) => {
  const node = useRef<HTMLSpanElement>(null);
  const from = useRef<number | null>(null);
  const text = useRef(show);
  text.current = show;
  useEffect(() => {
    const el = node.current!, start = from.current ?? 0, first = from.current === null;
    if (start === value || calm() || (first && flash)) { from.current = value; el.textContent = text.current(value); return; }
    if (flash) { el.classList.remove('tf-up', 'tf-down'); void el.offsetWidth; el.classList.add(value > start ? 'tf-up' : 'tf-down'); }
    let id = 0;
    const t0 = performance.now(), length = first ? 900 : 450;
    const step = (t: number) => {
      const k = Math.min(1, Math.max(0, (t - t0) / length)), v = start + (value - start) * (1 - (1 - k) ** 3);
      from.current = v;
      el.textContent = text.current(k < 1 ? v : value);
      if (k < 1) id = requestAnimationFrame(step); else from.current = value;
    };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [value, flash]);
  return <span ref={node} className={`tabular-nums ${className}`} />;
};

/** A ring filled from 0 to 1. */
export const Ring: React.FC<{ part: number; size: number; width?: number; color?: string; children?: React.ReactNode; className?: string }> = (
  { part, size, width = 3, color = 'url(#tf-ring)', children, className = '' }) => {
  const r = (size - width) / 2, c = 2 * Math.PI * r;
  return (
    <span className={`relative inline-flex items-center justify-center shrink-0 ${className}`} style={{ width: size, height: size }}>
      <svg width={size} height={size} className="absolute inset-0 -rotate-90" aria-hidden="true">
        <defs><linearGradient id="tf-ring" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#3b82f6" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient></defs>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#1f1f2e" strokeWidth={width} />
        {part > 0 && <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - Math.min(1, part))} style={{ transition: 'stroke-dashoffset .9s cubic-bezier(.2,.8,.2,1)' }} />}
      </svg>
      {children}
    </span>
  );
};

/** A bar that grows to `part` (0 to 1) when it appears. */
export const Grow: React.FC<{ part: number; className?: string; flow?: boolean }> = ({ part, className = 'bg-gradient-primary', flow }) => {
  const [w, setW] = useState(0);
  useEffect(() => { const id = requestAnimationFrame(() => setW(Math.min(1, Math.max(0, part)))); return () => cancelAnimationFrame(id); }, [part]);
  return <span className="block h-1.5 rounded-full bg-trade-border overflow-hidden"><span className={`block h-full rounded-full tf-grow ${className} ${flow ? 'tf-flow' : ''}`} style={{ width: `${w * 100}%` }} /></span>;
};

/** Confetti from the middle of an element. Used once, when the daily goal is reached. */
export const burst = (el: Element | null) => {
  if (!el || calm()) return;
  const box = el.getBoundingClientRect(), b = document.createElement('div');
  b.className = 'tf-burst';
  b.style.left = `${box.left + box.width / 2}px`;
  b.style.top = `${box.top + box.height / 2}px`;
  for (let i = 0; i < 40; i++) {
    const p = document.createElement('i'), a = Math.random() * Math.PI * 2, d = 80 + Math.random() * 150;
    p.style.background = ['#00e676', '#3b82f6', '#8b5cf6', '#fbbf24', '#fff'][i % 5];
    p.style.setProperty('--x', `${Math.cos(a) * d}px`);
    p.style.setProperty('--y', `${Math.sin(a) * d - 40}px`);
    p.style.setProperty('--r', `${Math.random() * 720 - 360}deg`);
    b.appendChild(p);
  }
  document.body.appendChild(b);
  setTimeout(() => b.remove(), 1700);
};

/** 1:02:09 or 4:07 */
export const countdown = (seconds: number) => {
  const s = Math.max(0, Math.round(seconds)), pad = (n: number) => String(n).padStart(2, '0');
  return s >= 3600 ? `${Math.floor(s / 3600)}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}` : `${Math.floor(s / 60)}:${pad(s % 60)}`;
};

/** Placeholder blocks while a page loads. */
export const Loading: React.FC = () => (
  <div className="space-y-5" role="status" aria-label="Loading">
    <div className="skeleton h-44" />
    <div className="grid lg:grid-cols-3 gap-5"><div className="skeleton h-72 lg:col-span-2" /><div className="skeleton h-72" /></div>
  </div>
);
