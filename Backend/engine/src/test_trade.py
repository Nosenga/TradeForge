import os

import pytest
import requests


pytestmark = pytest.mark.integration


@pytest.fixture
def api_client():
    base_url = os.getenv("TRADEFORGE_TEST_BASE_URL", "http://localhost:8000")
    username = os.getenv("TRADEFORGE_TEST_USERNAME")
    password = os.getenv("TRADEFORGE_TEST_PASSWORD")
    if not username or not password:
        pytest.skip(
            "Set TRADEFORGE_TEST_USERNAME and TRADEFORGE_TEST_PASSWORD to run server tests"
        )

    try:
        response = requests.post(
            f"{base_url}/api/v1/auth/login",
            json={"username": username, "password": password},
            timeout=3,
        )
    except (requests.ConnectionError, requests.Timeout) as exc:
        pytest.skip(f"TradeForge server is unavailable at {base_url}: {exc}")

    response.raise_for_status()
    token = response.json()["access_token"]
    return base_url, {"Authorization": f"Bearer {token}"}


def test_trade_orders_and_positions(api_client):
    base_url, headers = api_client
    order_payloads = (
        {
            "symbol": "EURUSD",
            "action": "BUY",
            "lot_size": 0.01,
            "stop_loss": 1.16,
            "take_profit": 1.18,
        },
        {
            "symbol": "GBPUSD",
            "action": "SELL",
            "lot_size": 0.02,
            "stop_loss": 1.35,
            "take_profit": 1.32,
        },
    )

    for payload in order_payloads:
        response = requests.post(
            f"{base_url}/api/v1/trade/order",
            headers=headers,
            json=payload,
            timeout=10,
        )
        response.raise_for_status()
        assert response.json()["status"]

    orders_response = requests.get(
        f"{base_url}/api/v1/trade/orders",
        headers=headers,
        timeout=10,
    )
    orders_response.raise_for_status()
    assert isinstance(orders_response.json()["orders"], list)

    positions_response = requests.get(
        f"{base_url}/api/v1/trade/positions",
        headers=headers,
        timeout=10,
    )
    positions_response.raise_for_status()
    assert isinstance(positions_response.json()["positions"], list)
