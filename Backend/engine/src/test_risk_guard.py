import pytest

from risk_guard import RiskLimits, check_order

ON = RiskLimits(live_trading_enabled=True, max_lot_size=0.1, max_open_positions=2,
                max_daily_loss_percent=2.0, allowed_symbols=["EURUSD", "XAUUSD"])
DEMO = {"trade_mode": "DEMO", "balance": 1000.0, "equity": 1000.0}


def ok(**kw):
    args = dict(symbol="EURUSD", action="BUY", lot_size=0.05, price=1.1000,
                stop_loss=1.0950, account=DEMO, open_positions=[],
                day_start_balance=1000.0, limits=ON)
    args.update(kw)
    return check_order(**args)


def test_valid_demo_order_passes():
    assert ok().allowed


def test_kill_switch_off_by_default(monkeypatch):
    monkeypatch.delenv("LIVE_TRADING_ENABLED", raising=False)
    d = ok(limits=None)
    assert not d and "switched off" in d.reason


@pytest.mark.parametrize("mode", ["REAL", "CONTEST", "", None])
def test_only_demo_accounts(mode):
    d = ok(account={"trade_mode": mode, "balance": 1000, "equity": 1000})
    assert not d and "DEMO" in d.reason


def test_symbol_allow_list():
    assert not ok(symbol="BTCUSD")


def test_stop_loss_required_and_on_correct_side():
    assert not ok(stop_loss=None)
    assert not ok(stop_loss=1.1050)                       # BUY with SL above entry
    assert ok(action="SELL", stop_loss=1.1050).allowed
    assert not ok(action="SELL", stop_loss=1.0950)


def test_lot_cap():
    assert ok(lot_size=0.1).allowed
    assert not ok(lot_size=0.11)
    assert not ok(lot_size=0)


def test_position_limits():
    assert not ok(open_positions=[{"symbol": "XAUUSD"}, {"symbol": "USDJPY"}])
    assert not ok(open_positions=[{"symbol": "EURUSD"}])  # one per symbol
    assert ok(open_positions=[{"symbol": "XAUUSD"}]).allowed


def test_daily_loss_limit_counts_open_losses():
    assert ok(account={**DEMO, "equity": 981.0}).allowed   # -1.9%
    d = ok(account={**DEMO, "equity": 980.0})              # -2.0%
    assert not d and "Daily loss" in d.reason


def test_limits_from_env(monkeypatch):
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    monkeypatch.setenv("LIVE_MAX_LOT_SIZE", "0.02")
    monkeypatch.setenv("LIVE_ALLOWED_SYMBOLS", "eurusd, xauusd")
    lim = RiskLimits.from_env()
    assert lim.live_trading_enabled and lim.max_lot_size == 0.02
    assert lim.allowed_symbols == ["EURUSD", "XAUUSD"]
