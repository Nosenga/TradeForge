import React, { useEffect, useRef, useState } from 'react';
import { ColorType, type DeepPartial, type TimeChartOptions, type UTCTimestamp } from 'lightweight-charts';

// What the Charts and the Replay page share.

export const SYMBOLS = ['XAUUSD', 'XAGUSD', 'BTCUSD', 'USA100', 'USDJPY'];
export const FRAMES: [number, string][] = [[5, '5m'], [15, '15m'], [60, '1h'], [240, '4h'], [1440, '1D']];
export const UP = '#00e676', DOWN = '#ff3d57', BLUE = '#3b82f6', VIOLET = '#a78bfa', GOLD = '#fbbf24', GREY = '#a0a0b0';

export const recall = <T extends object>(key: string, base: T): T => {
  try { return { ...base, ...JSON.parse(localStorage.getItem(key) || '{}') }; } catch { return base; }
};
// The library draws every time as if it were UTC, so times are moved to your own clock first. Daily candles keep their date.
export const shift = (t: number, minutes: number) => (minutes === 1440 ? t : t - new Date(t * 1000).getTimezoneOffset() * 60) as UTCTimestamp;

export const Pill: React.FC<{ on: boolean; onClick: () => void; children: React.ReactNode; title?: string }> = ({ on, onClick, children, title }) => (
  <button type="button" aria-pressed={on} onClick={onClick} title={title}
    className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${on ? 'bg-trade-blue/20 text-text-primary' : 'text-text-secondary hover:text-text-primary'}`}>{children}</button>
);

/** How every chart looks. */
export const LOOK: DeepPartial<TimeChartOptions> = {
  autoSize: true, layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: GREY, fontFamily: 'Inter, sans-serif', panes: { separatorColor: '#1f1f2e', enableResize: false } },
  grid: { vertLines: { color: '#ffffff0a' }, horzLines: { color: '#ffffff0a' } }, rightPriceScale: { borderColor: '#1f1f2e' },
  timeScale: { timeVisible: true, secondsVisible: false, borderColor: '#1f1f2e', rightOffset: 12 }, crosshair: { mode: 0 },
};

/** Full screen: the chart with its drawing tools and layers. Browsers that can't do it (iPhone) get a chart that fills the window. */
export const useFull = () => {
  const panel = useRef<HTMLElement>(null);
  const [full, setFull] = useState(false);
  const toggleFull = () => {
    if (full) { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); setFull(false); return; }
    setFull(true);
    panel.current?.requestFullscreen?.().catch(() => { /* it still fills the window */ });
  };
  useEffect(() => {
    if (!full) return;
    const change = () => { if (!document.fullscreenElement) setFull(false); };
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.fullscreenElement) setFull(false); };
    document.addEventListener('fullscreenchange', change);
    window.addEventListener('keydown', key);
    document.body.style.overflow = 'hidden';
    return () => { document.removeEventListener('fullscreenchange', change); window.removeEventListener('keydown', key); document.body.style.overflow = ''; };
  }, [full]);
  return { panel, full, toggleFull };
};
