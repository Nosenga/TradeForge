import os
from unittest.mock import Mock

import pytest
import requests
from dotenv import load_dotenv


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


def test_close_test_positions_continues_after_failure_and_handles_fetch_failure(monkeypatch):
    import test_trade

    old_error = requests.HTTPError("close failed")
    mock_get = Mock()
    mock_post = Mock()
    monkeypatch.setattr(test_trade.requests, "get", mock_get)
    monkeypatch.setattr(test_trade.requests, "post", mock_post)
    mock_get.return_value.json.return_value = {
        "positions": [
            {"position_id": "existing"},
            {"position_id": "created-1"},
            {"position_id": "created-2"},
        ]
    }
    failed_close = Mock()
    failed_close.raise_for_status.side_effect = old_error
    mock_post.side_effect = [failed_close, Mock()]

    failures = test_trade.close_test_positions(
        "http://localhost:8000", {}, {"existing"}
    )

    assert [failure["position_id"] for failure in failures] == ["created-1"]
    assert failures[0]["error"] == str(old_error)
    assert mock_post.call_count == 2
    assert "created-1" in mock_post.call_args_list[0].args[0]
    assert "created-2" in mock_post.call_args_list[1].args[0]

    mock_get.reset_mock()
    mock_post.reset_mock()
    mock_get.side_effect = requests.ConnectionError("fetch failed")
    fetch_failures = test_trade.close_test_positions(
        "http://localhost:8000", {}, set()
    )
    assert fetch_failures == [
        {"position_id": "fetch", "error": "fetch failed"}
    ]
    mock_post.assert_not_called()
