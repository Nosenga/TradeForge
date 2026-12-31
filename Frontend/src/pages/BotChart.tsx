import React, { useState } from 'react';
import IndicatorChart, { type ChartToggles } from '../components/IndicatorChart';

// Gold first: it is what the live bots trade.
const SYMBOLS = ['XAUUSD', 'EURUSD', 'GBPUSD', 'USDJPY', 'BTCUSD'];
const TIMEFRAMES = ['5m', '15m', '1h', '4h', '1d'];

const TOGGLES: [keyof ChartToggles, string][] = [
  ['ema', 'EMA 20/50/200'],
  ['trades', 'Bot trades + SL/TP'],
  ['bollinger', 'Bollinger'],
  ['rsi', 'RSI'],
  ['macd', 'MACD'],
];

const priceDigits = (symbol: string) =>
  symbol.includes('JPY') ? 3 : symbol.startsWith('XAU') || symbol.startsWith('BTC') ? 2 : 5;

const BotChart: React.FC = () => {
  const [symbol, setSymbol] = useState('XAUUSD');
  const [timeframe, setTimeframe] = useState('4h');
  const [show, setShow] = useState<ChartToggles>({ ema: true, trades: true, bollinger: false, rsi: false, macd: false });
  const [info, setInfo] = useState<{ at: Date; livePrice: number | null; note: string | null } | null>(null);

  const selectCls =
    'bg-trade-card border border-trade-border rounded-lg px-4 py-2 text-white focus:outline-none focus:border-blue-500';

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Bot chart</h1>
          <p className="text-gray-500 text-xs">
            Last 500 closed candles, refreshed every minute. Times in your local time.
            {info && (
              <>
                {' '}Updated {info.at.toLocaleTimeString()}
                {info.livePrice !== null && ` · live ${info.livePrice.toFixed(priceDigits(symbol))}`}
              </>
            )}
          </p>
        </div>
        <div className="flex gap-3">
          <select value={symbol} onChange={(e) => { setInfo(null); setSymbol(e.target.value); }} className={selectCls}>
            {SYMBOLS.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          <select value={timeframe} onChange={(e) => { setInfo(null); setTimeframe(e.target.value); }} className={selectCls}>
            {TIMEFRAMES.map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="flex flex-wrap gap-4">
        {TOGGLES.map(([key, label]) => (
          <label key={key} className="flex items-center gap-2 text-gray-400 text-sm">
            <input
              type="checkbox"
              checked={show[key]}
              onChange={(e) => setShow({ ...show, [key]: e.target.checked })}
              className="rounded bg-trade-bg border-trade-border"
            />
            {label}
          </label>
        ))}
      </div>
      {show.trades && info?.note && <p className="text-gray-500 text-xs">MT5 trades not shown: {info.note}</p>}

      <IndicatorChart key={`${symbol}-${timeframe}`} symbol={symbol} timeframe={timeframe} show={show} onUpdated={setInfo} />
    </div>
  );
};

export default BotChart;
