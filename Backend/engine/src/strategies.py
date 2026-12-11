"""
Strategy Engine
Connects signals to market data and stores strategies in database
"""

import pandas as pd
from signals import get_signal_for_symbol, generate_combined_signal, run_strategy
from market_data import get_or_fetch_market_data


def analyze_symbol(symbol, timeframe="1h", limit=100, strategy_id=1):
    """
    Analyze a symbol and generate a trading signal.
    
    Args:
        symbol: Symbol name (e.g., 'EURUSD')
        timeframe: Timeframe (e.g., '1h', '4h', '1d')
        limit: Number of candles to fetch
    
    Returns:
        dict with signal, price, and indicators
    """
    # Fetch market data from database
    data = get_or_fetch_market_data(symbol, timeframe, limit)
    
    if not data or len(data) < 20:
        return {
            "error": f"Insufficient data for {symbol} ({timeframe})",
            "symbol": symbol
        }
    
    # Convert to DataFrame
    df = pd.DataFrame(data)
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df.set_index('timestamp', inplace=True)
    df.sort_index(inplace=True)
    
    # Generate signal
    signal = run_strategy(strategy_id, df)

    import pro_strategies as pro
    atr_series = pro.atr(df)
    atr_now = float(atr_series.iloc[-1]) if len(df) > pro.ATR_P else None

    # Strategies 5-8 on M15/H1: only trade with the H4 trend (SignalForge rule)
    if (strategy_id in pro.PRO_IDS and timeframe in ("5m", "15m", "1h")
            and signal.get('action') in ('BUY', 'SELL')):
        htf = get_or_fetch_market_data(symbol, "4h", 300)
        htf_df = pd.DataFrame(htf or [])
        trend = None
        if len(htf_df) >= pro.MIN_BARS:
            htf_df['timestamp'] = pd.to_datetime(htf_df['timestamp'])
            htf_df = htf_df.set_index('timestamp').sort_index()
            bar_close = df.index[-1] + pd.Timedelta(seconds={"5m": 300, "15m": 900, "1h": 3600}[timeframe])
            trend = pro.htf_trend_lookup(htf_df, 4 * 3600)(bar_close)
        if not pro.htf_agrees(signal, trend):
            signal = {"action": "HOLD", "confidence": 0.0, "strategy": signal.get('strategy'),
                      "reasons": [f"{signal['action']} skipped: H4 trend is {trend or 'unknown'}"]
                                 + list(signal.get('reasons', []))}
    
    # Add market data to response
    latest_price = float(df.iloc[-1]['close'])
    latest_timestamp = df.index[-1].isoformat()

    return {
        "symbol":symbol,
        "timestamp": latest_timestamp,
        "price": latest_price,
        "action": signal['action'],
        "confidence": signal['confidence'],
        "reasons": signal['reasons'],
        "strategy": signal.get('strategy', 'Unknown'),
        "strategy_id": strategy_id,
        # price distance for an ATR/structure stop (strategies 5-8), and ATR14 now
        "sl_distance": signal.get('sl_distance'),
        "atr": atr_now,
    }


def get_strategy_signal(strategy_id, symbol, timeframe="1h", limit=100):
    """
    Get signal for a specific strategy (future: custom strategies)
    For now, uses the default combined strategy.
    """
    # Currently using default strategy
    # Later this will load custom strategies from database
    return analyze_symbol(symbol, timeframe, limit, strategy_id=strategy_id)


# ============================================
# TEST BLOCK
# ============================================

if __name__ == "__main__":
    print("=" * 60)
    print("TESTING STRATEGY ENGINE")
    print("=" * 60)
    
    # Test with EURUSD
    result = analyze_symbol("EURUSD", "1h", 50)
    
    if 'error' in result:
        print(f"❌ Error: {result['error']}")
    else:
        print(f"📊 Symbol: {result['symbol']}")
        print(f"📊 Price: {result['price']}")
        print(f"📊 Action: {result['action']}")
        print(f"📊 Confidence: {result['confidence']*100:.1f}%")
        print("\nReasons:")
        for reason in result['reasons']:
            print(f"  - {reason}")