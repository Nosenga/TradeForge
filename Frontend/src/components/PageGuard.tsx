import React from 'react';

/** If one page breaks, the menu stays and this shows instead of an empty screen. */
class PageGuard extends React.Component<{ children: React.ReactNode }, { broken: boolean }> {
  state = { broken: false };
  static getDerivedStateFromError() { return { broken: true }; }
  componentDidCatch(error: Error) { console.error('Page error:', error); }
  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <div className="glass p-8 text-center" role="alert">
        <p className="text-text-primary font-semibold">This page ran into a problem.</p>
        <p className="text-sm text-text-secondary mt-1">The rest of TradeForge still works. Loading it again usually fixes it.</p>
        <button className="btn-primary mt-4" onClick={() => window.location.reload()}>Load again</button>
      </div>
    );
  }
}

export default PageGuard;
