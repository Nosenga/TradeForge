import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  createChart,
  createSeriesMarkers,
  ColorType,
  CandlestickSeries,
  LineSeries,
  HistogramSeries,
  LineStyle,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts';
import api, { marketData } from '../api/client';
import { bollinger, ema, macd, rsi, type Num } from '../lib/ta';

export interface ChartToggles {
  ema: boolean;
  bollinger: boolean;
  rsi: boolean;
  macd: boolean;
  trades: boolean;
}

interface Props {
  symbol: string;
  timeframe: string;
  show: ChartToggles;
  onUpdated?: (info: { at: Date; livePrice: number | null; note: string | null }) => void;
}

interface Candle {
  time: UTCTimestamp;
  open: number;
  high: number;
  low: number;
  close: number;
}

interface Mt5Deal {
  time: string;
  side: 'BUY' | 'SELL';
  entry: 'in' | 'out';
  price: number;
  lots: number;
  profit: number | null;
}

interface OpenPosition {
  action: 'BUY' | 'SELL';
  entry_price: number;
  stop_loss: number | null;
  take_profit: number | null;
  lots?: number;
}

interface PaperOrder {
  time: string;
  side: 'BUY' | 'SELL';
  price: number | null;
  status: string;
}

interface ChartTrades {
  mt5_open: OpenPosition[];
  mt5_deals: Mt5Deal[];
  paper_open: OpenPosition[];
  paper_orders: PaperOrder[];
  mt5_note: string | null;
}

const CANDLES = 500;
const REFRESH_MS = 60_000;
const GREEN = '#00e676';
const RED = '#ff3d57';

// The API sends naive UTC timestamps ("2026-12-15T16:00:00"); read them as UTC,
// then shift by the browser's offset so the time axis shows your local time.
const utcMs = (ts: string) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(ts) ? ts : `${ts}Z`).getTime();
const toChartTime = (ms: number) =>
  Math.floor((ms - new Date(ms).getTimezoneOffset() * 60_000) / 1000) as UTCTimestamp;

const line = (times: UTCTimestamp[], values: Num[]) =>
  values.flatMap((v, i) => (v === null || Number.isNaN(v) ? [] : [{ time: times[i] as Time, value: v }]));

// Candle that contains time t (markers must sit on an existing candle).
const candleAt = (times: UTCTimestamp[], t: number): UTCTimestamp | null => {
  if (!times.length || t < times[0]) return null;
  let lo = 0;
  let hi = times.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (times[mid] <= t) lo = mid;
    else hi = mid - 1;
  }
  return times[lo];
};

const chartOptions = {
  autoSize: true,
  layout: { background: { type: ColorType.Solid, color: '#0a0e17' }, textColor: '#e5e7eb' },
  grid: { vertLines: { color: '#1f2937' }, horzLines: { color: '#1f2937' } },
  timeScale: { timeVisible: true, secondsVisible: false },
};

const IndicatorChart: React.FC<Props> = ({ symbol, timeframe, show, onUpdated }) => {
  const mainRef = useRef<HTMLDivElement>(null);
  const rsiRef = useRef<HTMLDivElement>(null);
  const macdRef = useRef<HTMLDivElement>(null);

  const charts = useRef<IChartApi[]>([]);
  const series = useRef<Record<string, ISeriesApi<any>>>({});
  const markers = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const priceLines = useRef<IPriceLine[]>([]);
  const lastTrades = useRef<ChartTrades | null>(null);
  const lastTimes = useRef<UTCTimestamp[]>([]);
  const showRef = useRef(show);
  showRef.current = show;
  const onUpdatedRef = useRef(onUpdated);
  onUpdatedRef.current = onUpdated;

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const drawTrades = useCallback(() => {
    const candles = series.current.candles;
    if (!candles) return;
    priceLines.current.forEach((pl) => candles.removePriceLine(pl));
    priceLines.current = [];
    const trades = lastTrades.current;
    const times = lastTimes.current;
    if (!showRef.current.trades || !trades || !times.length) {
      markers.current?.setMarkers([]);
      return;
    }

    const list: SeriesMarker<Time>[] = [];
    for (const d of trades.mt5_deals) {
      const t = candleAt(times, toChartTime(utcMs(d.time)));
      if (t === null) continue;
      if (d.entry === 'in') {
        list.push({
          time: t,
          position: d.side === 'BUY' ? 'belowBar' : 'aboveBar',
          shape: d.side === 'BUY' ? 'arrowUp' : 'arrowDown',
          color: d.side === 'BUY' ? GREEN : RED,
          text: `MT5 ${d.side} ${d.lots}`,
        });
      } else {
        const p = d.profit ?? 0;
        list.push({
          time: t,
          position: 'aboveBar',
          shape: 'circle',
          color: p >= 0 ? GREEN : RED,
          text: `exit ${p >= 0 ? '+' : ''}${p.toFixed(2)}`,
        });
      }
    }
    for (const o of trades.paper_orders) {
      const t = candleAt(times, toChartTime(utcMs(o.time)));
      if (t === null) continue;
      list.push({
        time: t,
        position: o.side === 'BUY' ? 'belowBar' : 'aboveBar',
        shape: o.side === 'BUY' ? 'arrowUp' : 'arrowDown',
        color: '#60a5fa',
        text: `paper ${o.side}`,
      });
    }
    list.sort((a, b) => (a.time as number) - (b.time as number));
    markers.current?.setMarkers(list);

    const addLines = (p: OpenPosition, who: string) => {
      const add = (price: number | null, color: string, title: string, style = LineStyle.Dashed) => {
        if (price) priceLines.current.push(candles.createPriceLine({ price, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true, title }));
      };
      add(p.entry_price, '#9ca3af', `${who} ${p.action} entry`, LineStyle.Solid);
      add(p.stop_loss, RED, `${who} SL`);
      add(p.take_profit, GREEN, `${who} TP`);
    };
    trades.mt5_open.forEach((p) => addLines(p, 'MT5'));
    trades.paper_open.forEach((p) => addLines(p, 'Paper'));
  }, []);

  const load = useCallback(
    async (first: boolean) => {
      if (first) {
        setLoading(true);
        setError('');
      }
      const mine = series.current;                      // another market was picked meanwhile? Then this answer is too late
      try {
        const [candleRes, tradesRes, latestRes] = await Promise.all([
          marketData.getOHLCV(symbol, timeframe, CANDLES),
          api.get(`/api/v1/chart/trades/${symbol}`).catch(() => null),
          marketData.getLatest(symbol).catch(() => null),
        ]);
        if (series.current !== mine) return;
        setError('');
        const raw: any[] = Array.isArray(candleRes.data) ? candleRes.data : candleRes.data?.data || [];
        if (!raw.length) {
          if (first) setError(`No data available for ${symbol} (${timeframe}). Is MT5 open?`);
          return;
        }
        const seen = new Set<number>();
        const data: Candle[] = raw
          .map((c) => ({
            time: toChartTime(utcMs(c.timestamp)),
            open: Number(c.open),
            high: Number(c.high),
            low: Number(c.low),
            close: Number(c.close),
          }))
          .sort((a, b) => a.time - b.time)
          .filter((c) => (seen.has(c.time) ? false : (seen.add(c.time), true)));

        const times = data.map((c) => c.time);
        const closes = data.map((c) => c.close);
        const s = series.current;
        s.candles?.setData(data);
        s.ema20?.setData(line(times, ema(closes, 20)));
        s.ema50?.setData(line(times, ema(closes, 50)));
        s.ema200?.setData(line(times, ema(closes, 200)));
        const bb = bollinger(closes, 20, 2);
        s.bbUp?.setData(line(times, bb.upper));
        s.bbMid?.setData(line(times, bb.mid));
        s.bbLow?.setData(line(times, bb.lower));
        const r = line(times, rsi(closes, 14));
        s.rsi?.setData(r);
        const m = macd(closes);
        s.macd?.setData(line(times, m.line));
        s.macdSignal?.setData(line(times, m.signal));
        s.macdHist?.setData(
          m.hist.flatMap((v, i) => (v === null ? [] : [{ time: times[i] as Time, value: v, color: v >= 0 ? GREEN : RED }])),
        );

        lastTimes.current = times;
        lastTrades.current = tradesRes?.data ?? null;
        drawTrades();
        if (first) charts.current[0]?.timeScale().fitContent();

        const live = latestRes?.data?.latest_price;
        onUpdatedRef.current?.({
          at: new Date(),
          livePrice: typeof live === 'number' ? live : live ? Number(live) : null,
          note: tradesRes?.data?.mt5_note ?? null,
        });
      } catch (err) {
        console.error('Chart error:', err);
        if (first && series.current === mine) setError('Failed to load chart data. Is the backend running?');
      } finally {
        if (first && series.current === mine) setLoading(false);
      }
    },
    [symbol, timeframe, drawTrades],
  );

  // Build the charts once per symbol/timeframe, then refresh data in place (keeps your zoom).
  useEffect(() => {
    if (!mainRef.current || !rsiRef.current || !macdRef.current) return;
    const main = createChart(mainRef.current, chartOptions);
    const rsiChart = createChart(rsiRef.current, chartOptions);
    const macdChart = createChart(macdRef.current, chartOptions);
    charts.current = [main, rsiChart, macdChart];

    const s: Record<string, ISeriesApi<any>> = {};
    s.candles = main.addSeries(CandlestickSeries, {
      upColor: GREEN, downColor: RED, borderUpColor: GREEN, borderDownColor: RED, wickUpColor: GREEN, wickDownColor: RED,
    });
    const overlay = { lineWidth: 1 as const, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false };
    s.ema20 = main.addSeries(LineSeries, { ...overlay, color: '#fbbf24', title: 'EMA 20' });
    s.ema50 = main.addSeries(LineSeries, { ...overlay, color: '#60a5fa', title: 'EMA 50' });
    s.ema200 = main.addSeries(LineSeries, { ...overlay, lineWidth: 2, color: '#a78bfa', title: 'EMA 200' });
    s.bbUp = main.addSeries(LineSeries, { ...overlay, color: '#f87171', lineStyle: LineStyle.Dotted });
    s.bbMid = main.addSeries(LineSeries, { ...overlay, color: '#9ca3af', lineStyle: LineStyle.Dotted });
    s.bbLow = main.addSeries(LineSeries, { ...overlay, color: '#f87171', lineStyle: LineStyle.Dotted });
    s.rsi = rsiChart.addSeries(LineSeries, { color: '#a855f7', lineWidth: 2, title: 'RSI 14' });
    s.rsi.createPriceLine({ price: 70, color: RED, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false, title: '' });
    s.rsi.createPriceLine({ price: 30, color: GREEN, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false, title: '' });
    s.macd = macdChart.addSeries(LineSeries, { color: '#60a5fa', lineWidth: 2, title: 'MACD' });
    s.macdSignal = macdChart.addSeries(LineSeries, { color: '#fb923c', lineWidth: 2, title: 'Signal' });
    s.macdHist = macdChart.addSeries(HistogramSeries, { color: '#60a5fa' });
    series.current = s;
    markers.current = createSeriesMarkers(s.candles, []);
    priceLines.current = [];

    // keep the lower panes scrolled/zoomed with the price chart
    main.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (!range) return;
      [rsiChart, macdChart].forEach((c) => {
        try {
          c.timeScale().setVisibleLogicalRange(range);
        } catch {
          // pane has no data yet
        }
      });
    });

    load(true);
    const timer = window.setInterval(() => load(false), REFRESH_MS);
    return () => {
      window.clearInterval(timer);
      charts.current.forEach((c) => c.remove());
      charts.current = [];
      series.current = {};
      markers.current = null;
      priceLines.current = [];
    };
  }, [load]);

  // Toggles only show/hide lines: no reload.
  useEffect(() => {
    const s = series.current;
    ['ema20', 'ema50', 'ema200'].forEach((k) => s[k]?.applyOptions({ visible: show.ema }));
    ['bbUp', 'bbMid', 'bbLow'].forEach((k) => s[k]?.applyOptions({ visible: show.bollinger }));
    drawTrades();
  }, [show, drawTrades]);

  return (
    <div className="bg-trade-card rounded-xl p-4 border border-trade-border relative">
      {(loading || error) && (
        <div
          className={`absolute inset-0 z-10 flex items-center justify-center rounded-xl bg-trade-card/90 ${
            error ? 'text-red-500' : 'text-gray-400'
          }`}
        >
          {error || 'Loading chart...'}
        </div>
      )}
      <div className="space-y-2">
        <div ref={mainRef} className="w-full h-[460px]" />
        <div ref={rsiRef} className="w-full h-[140px]" style={{ display: show.rsi ? 'block' : 'none' }} />
        <div ref={macdRef} className="w-full h-[140px]" style={{ display: show.macd ? 'block' : 'none' }} />
      </div>
    </div>
  );
};

export default IndicatorChart;
