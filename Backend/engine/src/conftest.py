import pytest


@pytest.fixture(autouse=True)
def _default_data_provider(monkeypatch):
    """Tests assume Twelve Data unless they opt in to MT5, whatever your .env says."""
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "twelvedata")
    monkeypatch.delenv("MT5_SERVER_UTC_OFFSET_HOURS", raising=False)
    monkeypatch.delenv("MT5_SYMBOL_SUFFIX", raising=False)
    monkeypatch.delenv("MT5_SYMBOL_MAP", raising=False)
    # Nor the login, the terminal path and the live limits: fake terminals and expected numbers don't know yours
    for key in ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER", "MT5_PATH", "MT5_OWNER_USERNAME", "LIVE_TRADING_ENABLED", "LIVE_ALLOWED_SYMBOLS",
                "LIVE_MAX_LOT_SIZE", "LIVE_MAX_OPEN_POSITIONS", "LIVE_MAX_DAILY_LOSS_PERCENT", "OVERVIEW_SYMBOLS", "FORGE_HUB_COMMANDS"):
        monkeypatch.delenv(key, raising=False)
    # Never send real Telegram alerts from a test run, whatever your .env says
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")


@pytest.fixture(autouse=True)
def _nothing_remembered():
    """What TradeForge remembers between requests to be faster must not leak from one test into the next."""
    import sys
    yield
    for module, names in {"auth": ["_known"], "market_data": ["_known_candles"], "news_calendar": ["_kept"], "paper_monitor": ["refreshed"],
                          "day_desk": ["_settings", "_saved", "_measured", "_journal_rows"], "replay": ["_kept"], "order_flow": ["_cells", "_since", "_klines", "_jobs", "_fresh"]}.items():
        for name in names:
            kept = getattr(sys.modules.get(module), name, None)
            if kept is not None:
                kept.clear()
    if "day_desk" in sys.modules:
        sys.modules["day_desk"]._board = (float("-inf"), None)


@pytest.fixture(autouse=True)
def _no_real_hub_pause(tmp_path, monkeypatch):
    """A /pause trade sent from Telegram (hub_state.json on this PC) must not pause the bots in the tests."""
    monkeypatch.setenv("FORGE_HUB_STATE_FILE", str(tmp_path / "hub_state.json"))   # for modules imported afresh
    import bot_scheduler
    monkeypatch.setattr(bot_scheduler, "HUB_STATE_FILE", str(tmp_path / "hub_state.json"))
    monkeypatch.setattr(bot_scheduler.bot_scheduler, "paused", False)
