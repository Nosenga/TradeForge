import os

import pytest
import requests
from dotenv import load_dotenv


pytestmark = pytest.mark.integration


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


def test_dashboard_returns_bot_data(api_client):
    base_url, headers = api_client

    response = requests.get(
        f"{base_url}/api/v1/dashboard",
        headers=headers,
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()

    assert isinstance(data.get("orders"), list)
    assert isinstance(data.get("positions"), list)
    assert isinstance(data.get("bots"), list)
