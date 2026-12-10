import pytest


@pytest.fixture(autouse=True)
def _default_data_provider(monkeypatch):
    """Tests assume Twelve Data unless they opt in to MT5, whatever your .env says."""
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "twelvedata")
    monkeypatch.delenv("MT5_SERVER_UTC_OFFSET_HOURS", raising=False)
    monkeypatch.delenv("MT5_SYMBOL_SUFFIX", raising=False)
    monkeypatch.delenv("MT5_SYMBOL_MAP", raising=False)
