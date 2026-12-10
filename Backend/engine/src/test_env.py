import os

import pytest


pytestmark = pytest.mark.integration


@pytest.fixture
def database_connection():
    from dotenv import load_dotenv

    load_dotenv()
    if not os.getenv("DATABASE_URL"):
        pytest.skip("DATABASE_URL is not set")

    import database

    connection = database.get_database_connection()
    if connection is None:
        pytest.skip("Database is unavailable or DATABASE_URL credentials are invalid")

    try:
        yield database, connection
    finally:
        database.release_connection(connection)


def test_connection(database_connection):
    _, connection = database_connection
    assert connection is not None


def test_tables(database_connection):
    database, _ = database_connection
    database.create_tables()
