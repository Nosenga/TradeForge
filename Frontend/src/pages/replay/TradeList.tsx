import React from 'react';
import { quote, signed, tone } from '../desk/shared';
import type { PracticeTrade } from './engine';
import { SETUPS, moment } from './types';

const ENDED = { target: 'target', stop: 'stop', hand: 'closed by you' };

const TradeList: React.FC<{ symbol: string; trades: PracticeTrade[]; hide: boolean; onChange: (t: PracticeTrade) => void; onShow: (t: PracticeTrade) => void }> = ({ symbol, trades, hide, onChange, onShow }) => {
  const list = trades.filter((t) => t.opened !== null).reverse();
  if (!list.length) return <p className="text-sm text-text-secondary">No trades yet. They show up here with their result, and you can say which setup it was.</p>;
  return (
    <div className="overflow-x-auto"><table className="w-full text-sm min-w-[52rem]">
      <thead><tr className="text-text-secondary text-xs text-left">{['Opened', 'Trade', 'Ended', 'Result', 'Setup', 'Followed plan', 'Note'].map((h) => <th key={h} className="font-medium py-1 pr-3">{h}</th>)}</tr></thead>
      <tbody>{list.map((t) => (
        <tr key={t.id} className="border-t border-trade-border">
          <td className="py-2 pr-3 whitespace-nowrap"><button type="button" title="Show it on the chart" className="text-trade-blue" onClick={() => onShow(t)}>{moment(t.opened!, hide)}</button></td>
          <td className="pr-3 whitespace-nowrap"><span className={t.side === 'BUY' ? 'text-trade-green' : 'text-trade-red'}>{t.side === 'BUY' ? 'Buy' : 'Sell'}</span> <span className="font-mono text-text-secondary">{quote(symbol, t.entry!)}</span></td>
          <td className="pr-3 whitespace-nowrap text-text-secondary">{t.why ? <>{ENDED[t.why]} <span className="font-mono">{quote(symbol, t.exit!)}</span></> : 'open'}</td>
          <td className={`pr-3 font-mono whitespace-nowrap ${tone(t.r)}`}>{t.r === null ? '-' : `${signed(t.r)}R`}</td>
          <td className="pr-3"><select aria-label="Setup" className="input py-1" value={t.setup ?? ''} onChange={(e) => onChange({ ...t, setup: e.target.value || null })}><option value="">Choose</option>{SETUPS.map((x) => <option key={x}>{x}</option>)}</select></td>
          <td className="pr-3"><select aria-label="Followed plan" className="input py-1" value={t.followed_plan === null ? '' : String(t.followed_plan)} onChange={(e) => onChange({ ...t, followed_plan: e.target.value === '' ? null : e.target.value === 'true' })}>
            <option value="">Choose</option><option value="true">Yes</option><option value="false">No</option></select></td>
          <td><input aria-label="Note" className="input py-1 min-w-[10rem]" maxLength={500} defaultValue={t.note} placeholder="What did you see?" onBlur={(e) => e.target.value !== t.note && onChange({ ...t, note: e.target.value })} /></td>
        </tr>))}</tbody>
    </table></div>
  );
};

export default TradeList;
