"""mt5_executor against a fake MetaTrader5 module (no terminal needed)."""
import sys
import types
from types import SimpleNamespace as NS

import pytest

import risk_guard

LIMITS = risk_guard.RiskLimits(live_trading_enabled=True, max_lot_size=0.1,
                               max_open_positions=3, max_daily_loss_percent=2.0,
                               allowed_symbols=["EURUSD", "XAUUSD"])


def make_fake(trade_mode=0, positions=(), deals=(), retcode=10009):
    m = types.ModuleType("MetaTrader5")
    m.ACCOUNT_TRADE_MODE_DEMO, m.ACCOUNT_TRADE_MODE_CONTEST, m.ACCOUNT_TRADE_MODE_REAL = 0, 1, 2
    m.POSITION_TYPE_BUY, m.POSITION_TYPE_SELL = 0, 1
    m.DEAL_TYPE_BUY, m.DEAL_TYPE_SELL = 0, 1
    m.ORDER_TYPE_BUY, m.ORDER_TYPE_SELL = 0, 1
    m.TRADE_ACTION_DEAL, m.ORDER_TIME_GTC = 1, 0
    m.ORDER_FILLING_FOK, m.ORDER_FILLING_IOC, m.ORDER_FILLING_RETURN = 0, 1, 2
    m.sent = []
    m.initialize = lambda: True
    m.terminal_info = lambda: None
    m.shutdown = lambda: None
    m.last_error = lambda: (0, "fake")
    m.account_info = lambda: NS(login=1, server="HFM-Demo", currency="USD", trade_mode=trade_mode,
                                balance=1000.0, equity=1000.0, margin_free=1000.0, leverage=100)
    m.positions_get = lambda: tuple(positions)
    m.history_deals_get = lambda a, b: tuple(deals)
    m.symbol_info = lambda s: NS(visible=True, filling_mode=2)
    m.symbol_select = lambda s, on: True
    m.symbol_info_tick = lambda s: NS(bid=1.1000, ask=1.1001)

    def order_send(req):
        m.sent.append(req)
        return NS(retcode=retcode, comment="done", order=555, price=req["price"])

    m.order_send = order_send
    return m


@pytest.fixture
def ex(monkeypatch):
    sys.modules.pop("mt5_executor", None)
    import mt5_executor
    monkeypatch.delenv("MT5_SYMBOL_SUFFIX", raising=False)
    yield mt5_executor
    sys.modules.pop("mt5_executor", None)


def use(ex, monkeypatch, fake):
    monkeypatch.setattr(ex, "_mt5", fake)
    return fake


def test_demo_order_is_sent_with_magic_sl_and_filling(ex, monkeypatch):
    fake = use(ex, monkeypatch, make_fake())
    r = ex.place_order("EURUSD", "BUY", 0.05, stop_loss=1.0950, take_profit=1.1101, limits=LIMITS)
    assert r["success"] and r["ticket"] == 555
    req = fake.sent[0]
    assert req["magic"] == ex.MAGIC and req["sl"] == 1.0950 and req["price"] == 1.1001
    assert req["type_filling"] == fake.ORDER_FILLING_IOC


def test_real_account_is_refused_before_sending(ex, monkeypatch):
    fake = use(ex, monkeypatch, make_fake(trade_mode=2))
    r = ex.place_order("EURUSD", "BUY", 0.05, stop_loss=1.0950, limits=LIMITS)
    assert not r["success"] and "DEMO" in r["reason"]
    assert fake.sent == []


def test_kill_switch_off_sends_nothing(ex, monkeypatch):
    fake = use(ex, monkeypatch, make_fake())
    off = risk_guard.RiskLimits(live_trading_enabled=False)
    assert not ex.place_order("EURUSD", "BUY", 0.05, stop_loss=1.0950, limits=off)["success"]
    assert fake.sent == []


def test_todays_closed_losses_count_towards_daily_limit(ex, monkeypatch):
    # balance 1000 now after losing 25 today -> started the day at 1025 -> -2.4%
    fake = use(ex, monkeypatch, make_fake(deals=[NS(type=0, profit=-25.0, commission=0.0, swap=0.0)]))
    r = ex.place_order("EURUSD", "BUY", 0.05, stop_loss=1.0950, limits=LIMITS)
    assert not r["success"] and "Daily loss" in r["reason"]
    assert fake.sent == []


def test_broker_rejection_is_reported(ex, monkeypatch):
    use(ex, monkeypatch, make_fake(retcode=10019))
    r = ex.place_order("EURUSD", "BUY", 0.05, stop_loss=1.0950, limits=LIMITS)
    assert not r["success"] and "10019" in r["reason"]


def test_symbol_suffix(ex, monkeypatch):
    monkeypatch.setenv("MT5_SYMBOL_SUFFIX", ".raw")
    assert ex.broker_symbol("eurusd") == "EURUSD.raw"


def test_close_all_only_touches_tradeforge_positions(ex, monkeypatch):
    mine = NS(ticket=1, symbol="EURUSD", type=0, volume=0.05, price_open=1.1, sl=1.09, tp=0.0,
              profit=-1.0, magic=770077)
    manual = NS(ticket=2, symbol="EURUSD", type=1, volume=0.10, price_open=1.1, sl=0.0, tp=0.0,
                profit=2.0, magic=0)
    fake = use(ex, monkeypatch, make_fake(positions=[mine, manual]))
    r = ex.close_all()
    assert r["closed"] == [1] and r["errors"] == []
    assert len(fake.sent) == 1
    req = fake.sent[0]
    assert req["position"] == 1 and req["type"] == fake.ORDER_TYPE_SELL and req["price"] == 1.1000


def test_missing_package_gives_clear_error(ex, monkeypatch):
    monkeypatch.setattr(ex, "_mt5", None)
    monkeypatch.setitem(sys.modules, "MetaTrader5", None)   # import -> ImportError
    with pytest.raises(RuntimeError, match="pip install MetaTrader5"):
        ex.connect()


def test_bot_style_pips_are_measured_from_live_price(ex, monkeypatch):
    fake = use(ex, monkeypatch, make_fake())
    r = ex.place_order("EURUSD", "BUY", 0.05, stop_loss=None,
                       stop_loss_pips=50, take_profit_pips=100, limits=LIMITS)
    assert r["success"]
    req = fake.sent[0]
    assert req["sl"] == pytest.approx(1.0951)   # ask 1.1001 - 50 pips
    assert req["tp"] == pytest.approx(1.1101)


def test_sell_pips_use_bid(ex, monkeypatch):
    fake = use(ex, monkeypatch, make_fake())
    ex.place_order("EURUSD", "SELL", 0.05, stop_loss=None,
                   stop_loss_pips=50, take_profit_pips=100, limits=LIMITS)
    req = fake.sent[0]
    assert req["sl"] == pytest.approx(1.1050) and req["tp"] == pytest.approx(1.0900)


def test_symbol_map_beats_suffix(ex, monkeypatch):
    monkeypatch.setenv("MT5_SYMBOL_SUFFIX", "b")
    monkeypatch.setenv("MT5_SYMBOL_MAP", "BTCUSD=BTCUSD.x, XAUUSD=GOLD")
    assert ex.broker_symbol("btcusd") == "BTCUSD.x"
    assert ex.broker_symbol("XAUUSD") == "GOLD"
    assert ex.broker_symbol("EURUSD") == "EURUSDb"


def test_find_symbols(ex, monkeypatch):
    fake = make_fake()
    fake.symbols_get = lambda group: (NS(name="BTCUSD.x", description="Bitcoin", visible=False),) if group == "*BTC*" else ()
    use(ex, monkeypatch, fake)
    assert ex.find_symbols("btc") == [{"name": "BTCUSD.x", "description": "Bitcoin", "visible": False}]


def test_btc_uses_dollar_pips_and_mapped_name(ex, monkeypatch):
    monkeypatch.setenv("MT5_SYMBOL_MAP", "BTCUSD=#BTCUSD")
    fake = make_fake()
    fake.symbol_info = lambda s: NS(visible=True, filling_mode=2) if s == "#BTCUSD" else None
    fake.symbol_info_tick = lambda s: NS(bid=90000.0, ask=90030.0)
    use(ex, monkeypatch, fake)
    lim = risk_guard.RiskLimits(live_trading_enabled=True, max_lot_size=0.1, max_open_positions=3,
                                max_daily_loss_percent=2.0, allowed_symbols=["BTCUSD"])
    r = ex.place_order("BTCUSD", "BUY", 0.01, stop_loss=None,
                       stop_loss_pips=500, take_profit_pips=1000, limits=lim)
    assert r["success"], r
    req = fake.sent[0]
    assert req["symbol"] == "#BTCUSD"
    assert req["sl"] == pytest.approx(89530.0) and req["tp"] == pytest.approx(91030.0)


# ---------------------------------------------------------------- auto-login from .env
SECRET = "s3cret-pw"


def _creds(monkeypatch, login="123456", password=SECRET, server="HFMarketsSC-Demo", path=""):
    for k, v in (("MT5_LOGIN", login), ("MT5_PASSWORD", password), ("MT5_SERVER", server), ("MT5_PATH", path)):
        monkeypatch.setenv(k, v)


def test_no_env_details_plain_initialize(ex, monkeypatch):
    _creds(monkeypatch, login="", password="", server="")
    fake = use(ex, monkeypatch, make_fake())
    calls = []
    fake.initialize = lambda *a, **kw: calls.append((a, kw)) or True
    ex.ensure_connected()
    assert calls == [((), {})]
    assert ex.account()["auto_login"] is False


def test_env_details_log_in_on_start(ex, monkeypatch):
    _creds(monkeypatch, path=r"C:\MT5\terminal64.exe")
    fake = use(ex, monkeypatch, make_fake())
    calls = []
    fake.initialize = lambda *a, **kw: calls.append((a, kw)) or True
    ex.ensure_connected()
    (args, kw), = calls
    assert args == (r"C:\MT5\terminal64.exe",)
    assert kw["login"] == 123456 and kw["password"] == SECRET and kw["server"] == "HFMarketsSC-Demo"
    assert ex.account()["auto_login"] is True


def test_open_terminal_on_other_account_switches(ex, monkeypatch):
    _creds(monkeypatch)
    fake = use(ex, monkeypatch, make_fake())
    fake.terminal_info = lambda: NS(connected=True)
    logins = []
    fake.login = lambda login, password, server, timeout: logins.append((login, server)) or True
    ex.ensure_connected()                               # fake account is login 1
    assert logins == [(123456, "HFMarketsSC-Demo")]
    fake.account_info = lambda: NS(login=123456, server="HFMarketsSC-Demo")
    ex.ensure_connected()
    assert len(logins) == 1                             # already on it: no re-login


def test_failed_login_error_never_shows_password(ex, monkeypatch):
    _creds(monkeypatch)
    fake = use(ex, monkeypatch, make_fake())
    fake.initialize = lambda *a, **kw: False
    fake.last_error = lambda: (-6, "Terminal: Authorization failed")
    with pytest.raises(RuntimeError) as e:
        ex.ensure_connected()
    assert "Authorization failed" in str(e.value) and SECRET not in str(e.value)
    assert SECRET not in str(ex.account())


def test_bad_login_number(ex, monkeypatch):
    _creds(monkeypatch, login="abc")
    use(ex, monkeypatch, make_fake())
    with pytest.raises(RuntimeError, match="account NUMBER"):
        ex.ensure_connected()


def test_failed_login_waits_before_retrying(ex, monkeypatch):
    _creds(monkeypatch)
    fake = use(ex, monkeypatch, make_fake())
    tries = []
    fake.initialize = lambda *a, **kw: tries.append(1) and False
    fake.last_error = lambda: (-6, f"Authorization failed for {SECRET}")   # even if MT5 echoed it
    with pytest.raises(RuntimeError) as e:
        ex.ensure_connected()
    assert SECRET not in str(e.value)
    with pytest.raises(RuntimeError, match="Retrying"):
        ex.ensure_connected()
    assert len(tries) == 1          # wrong passwords are not hammered at the broker
