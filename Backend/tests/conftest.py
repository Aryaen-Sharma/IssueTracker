import os
import sys
import uuid

import pytest

# Point the app at a separate test database *before* importing it, since
# config/database.py connects at import time. This keeps automated test
# runs from ever touching the real issue_tracker_db data.
os.environ["MONGO_DB_NAME"] = "issue_tracker_test_db"

# Backend/ isn't a package (routes/config/etc. use plain top-level imports
# like `import auth`), so it needs to be on sys.path the same way it would
# be if you ran `uvicorn main:app` from inside Backend/.
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import main  # noqa: E402
from config.database import collection_issues, collection_users  # noqa: E402


@pytest.fixture(scope="session")
def client():
    return TestClient(main.app)


# bcrypt is slow on purpose. Its fastest setting is fine for throwaway test
# accounts, and keeps the suite quick.
auth.bcrypt_context.update(bcrypt__rounds=4)


@pytest.fixture
def sign_up(client):
    """Returns a function that signs up an account. Every account made with
    it is deleted after the test, along with its issues.
    """
    usernames = []

    def _sign_up(username, password="testpass123", **extra):
        usernames.append(username)
        body = {"username": username, "password": password, **extra}
        return client.post("/auth/user", json=body)

    yield _sign_up

    for username in usernames:
        user = collection_users.find_one({"username": username})
        if user:
            collection_issues.delete_many({"owner_id": str(user["_id"])})
            collection_users.delete_one({"_id": user["_id"]})


def _new_user(sign_up):
    user = {"username": f"pytest_{uuid.uuid4().hex[:10]}", "password": "testpass123"}
    sign_up(**user)
    return user


def _log_in(client, user):
    token = client.post("/auth/token", data=user).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def test_user(sign_up):
    """Registers a fresh user for each test, so tests never depend on or
    interfere with each other's data.
    """
    return _new_user(sign_up)


@pytest.fixture
def other_user(sign_up):
    """A second account, for checking that users can't affect each other."""
    return _new_user(sign_up)


@pytest.fixture
def auth_headers(client, test_user):
    """Logs the test user in and returns ready-to-use auth headers."""
    return _log_in(client, test_user)


@pytest.fixture
def other_headers(client, other_user):
    return _log_in(client, other_user)


@pytest.fixture
def issue_id(client, auth_headers):
    """An ordinary issue that belongs to the test user."""
    response = client.post(
        "/auth/createIssue",
        json={
            "title": "Original title",
            "description": "Original description",
            "status": "Open",
            "priority": "Low",
        },
        headers=auth_headers,
    )
    return response.json()["id"]
