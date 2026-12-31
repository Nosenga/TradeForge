import React from 'react';
import JournalTab from './desk/Journal';
import LabTab from './desk/Lab';
import TodayTab from './desk/Today';

const VIEWS = {
  today: { title: ['Day', 'Desk'], about: 'Your plan, your markets and when to stop.', page: TodayTab },
  journal: { title: ['Trade', 'journal'], about: 'What your own trades say about you.', page: JournalTab },
  lab: { title: ['Strategy', 'lab'], about: 'It finds, tests and combines strategies. It never places a trade.', page: LabTab },
} as const;

const Desk: React.FC<{ view?: keyof typeof VIEWS }> = ({ view = 'today' }) => {
  const { title, about, page: Page } = VIEWS[view];
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl sm:text-4xl font-bold text-text-primary">{title[0]} <span className="gradient-text">{title[1]}</span></h1>
        <p className="text-sm text-text-secondary mt-1.5">{about}</p>
      </div>
      <Page />
    </div>
  );
};

export default Desk;
