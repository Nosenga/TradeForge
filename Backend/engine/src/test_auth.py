from datetime import timedelta

import pytest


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
