import os

import pytest
import requests
from dotenv import load_dotenv


pytestmark = pytest.mark.integration


def close_test_positions(base_url, headers, initial_position_ids):
    failures = []
    try:
        positions_response = requests.get(
            f"{base_url}/api/v1/trade/positions",
            headers=headers,
            timeout=10,
        )
        positions_response.raise_for_status()
        positions = positions_response.json()["positions"]
    except (requests.RequestException, requests.HTTPError) as exc:
        return [{"position_id": "fetch", "error": str(exc)}]

    for position in positions:
        position_id = position["position_id"]
        if position_id in initial_position_ids:
            continue
        try:
            close_response = requests.post(
                f"{base_url}/api/v1/trade/close/{position_id}",
                headers=headers,
                timeout=10,
            )
            close_response.raise_for_status()
        except (requests.RequestException, requests.HTTPError) as exc:
            failures.append({"position_id": position_id, "error": str(exc)})
    return failures


@pytest.fixture
def api_client():
    load_dotenv()
    base_url = os.getenv("TRADEFORGE_TEST_BASE_URL", "http://localhost:8000")
    username = os.environ.get("TRADEFORGE_TEST_USERNAME")
    password = os.environ.get("TRADEFORGE_TEST_PASSWORD")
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


@pytest.mark.integration
def test_trade_orders_and_positions(api_client):
    base_url, headers = api_client
    positions_response = requests.get(
        f"{base_url}/api/v1/trade/positions",
        headers=headers,
        timeout=10,
    )
    positions_response.raise_for_status()
    initial_position_ids = {
        position["position_id"]
        for position in positions_response.json()["positions"]
    }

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

    try:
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
    finally:
        failures = close_test_positions(base_url, headers, initial_position_ids)
        if failures:
            failed_ids = [failure["position_id"] for failure in failures]
            raise AssertionError(
                f"Failed to close test-created positions {failed_ids}: {failures}"
            )
