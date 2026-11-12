from datetime import timedelta
import os

import pytest
from dotenv import load_dotenv


@pytest.fixture
def auth_module(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "unit-test-secret")

    import psycopg2.pool

    monkeypatch.setattr(psycopg2.pool, "SimpleConnectionPool", lambda *args, **kwargs: None)

    import auth

    return auth


def test_password_hashing_and_verification(auth_module):
    password = "unit-test-password"
    password_hash = auth_module.get_password_hash(password)

    assert password_hash != password
    assert auth_module.verify_password(password, password_hash)
    assert not auth_module.verify_password("incorrect-password", password_hash)


def test_access_token_creation_and_decoding(auth_module):
    token = auth_module.create_access_token(
        {"sub": "unit-test-user"},
        expires_delta=timedelta(minutes=5),
    )

    payload = auth_module.decode_token(token)

    assert payload["sub"] == "unit-test-user"
    assert isinstance(payload["exp"], int)


@pytest.mark.integration
def test_configured_password_matches_current_user_hash(auth_module):
    load_dotenv()
    username = os.environ.get("TRADEFORGE_TEST_USERNAME")
    password = os.environ.get("TRADEFORGE_TEST_PASSWORD")
    database_url = os.environ.get("DATABASE_URL")
    if not username or not password:
        pytest.skip(
            "Set TRADEFORGE_TEST_USERNAME and TRADEFORGE_TEST_PASSWORD to verify the stored password"
        )
    if not database_url:
        pytest.skip("DATABASE_URL is not set")

    import psycopg2

    try:
        connection = psycopg2.connect(database_url, connect_timeout=3)
    except psycopg2.OperationalError:
        pytest.skip("Database is unavailable for password verification")

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT password_hash FROM users WHERE username = %s",
                (username,),
            )
            row = cursor.fetchone()
    finally:
        connection.close()

    if row is None:
        pytest.skip(f"No database user found for TRADEFORGE_TEST_USERNAME={username}")
    assert auth_module.verify_password(password, row[0])
