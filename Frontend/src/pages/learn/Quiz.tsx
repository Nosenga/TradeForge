import React, { useState } from 'react';
import type { Check } from './lessons';

export const Quiz: React.FC<{ check: Check; onRight?: () => void }> = ({ check, onRight }) => {
  const [picked, setPicked] = useState<number | null>(null);
  const right = picked === check.answer;
  return (
    <div className="rounded-xl border border-trade-border bg-trade-bg/60 p-4">
      <p className="font-semibold text-text-primary text-sm">{check.ask}</p>
      <div className="mt-3 space-y-2">{check.options.map((o, i) => (
        <button key={o} aria-pressed={picked === i} disabled={right} onClick={() => { setPicked(i); if (i === check.answer) onRight?.(); }}
          className={`block w-full text-left text-sm rounded-lg border px-3 py-2 transition-colors ${picked === i ? (right ? 'border-trade-green text-trade-green' : 'border-trade-red text-trade-red') : 'border-trade-border text-text-secondary hover:border-trade-blue/50 hover:text-text-primary'}`}>{o}</button>
      ))}</div>
      {picked !== null && <p className="text-sm mt-3 text-text-secondary" aria-live="polite">{right ? <><b className="text-trade-green">Right. </b>{check.because}</> : 'Not this one. Try again.'}</p>}
    </div>
  );
};
