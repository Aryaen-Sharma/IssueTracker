"""Tests for who can reach what: every private route needs a valid login, users
can only touch their own issues, and some fields can only be set by the server.
"""

import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

import auth
import main
from config.database import collection_users

UNKNOWN_ID = "64b7f9f9f9f9f9f9f9f9f9f9"

# Built from the app itself, so a new route that forgets the login check fails.
PUBLIC_ROUTES = {"/auth/health", "/auth/user", "/auth/token"}
PRIVATE_ROUTES = [
    (method, route.path.replace("{id}", UNKNOWN_ID))
    for route in main.app.routes
    if route.path.startswith("/auth") and route.path not in PUBLIC_ROUTES
    for method in route.methods
]


@pytest.mark.parametrize("method, path", PRIVATE_ROUTES)
def test_private_route_needs_a_login(client, method, path):
    assert client.request(method, path).status_code == 401


### TOKENS ###


def _claims(**changes):
    return {
        "sub": "someone",
        "id": UNKNOWN_ID,
        "is_admin": False,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        **changes,
    }


def _sign(claims, key=auth.SECRET_KEY):
    return jwt.encode(claims, key, algorithm=auth.ALGORITHM)


def _encode(part):
    return base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=")


def test_valid_token_is_accepted(client):
    """The bad tokens below are this one with a single thing wrong."""
    headers = {"Authorization": f"Bearer {_sign(_claims())}"}
    assert client.get("/auth/", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "token",
    [
        "not-a-token",
        _sign(_claims(exp=datetime.now(timezone.utc) - timedelta(minutes=1))),
        _sign(_claims(), key="a-different-secret"),
        _sign(_claims(sub=None)),
        _sign(_claims(id=None)),
        f"{_encode({'alg': 'none'})}.{_encode({'sub': 'someone', 'id': UNKNOWN_ID})}.",
    ],
    ids=["garbage", "expired", "wrong key", "no username", "no user id", "unsigned"],
)
def test_bad_token_is_rejected(client, token):
    response = client.get("/auth/", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_user_cannot_become_admin_by_editing_their_token(client, auth_headers):
    header, _, signature = auth_headers["Authorization"].split(".")
    payload = jwt.get_unverified_claims(auth_headers["Authorization"].split()[1])
    edited = f"{header}.{_encode({**payload, 'is_admin': True})}.{signature}"

    response = client.get("/auth/", headers={"Authorization": edited})
    assert response.status_code == 401


### OTHER PEOPLE'S ISSUES ###


@pytest.mark.parametrize("as_admin", [False, True], ids=["user", "admin"])
@pytest.mark.parametrize(
    "method, suffix, body",
    [
        ("GET", "", None),
        ("PATCH", "", {"title": "Changed by someone else"}),
        ("DELETE", "", None),
        ("POST", "/comments", {"body": "Left by someone else"}),
    ],
    ids=["read", "edit", "delete", "comment"],
)
def test_other_users_issue_is_off_limits(
    client, auth_headers, other_headers, issue_id, method, suffix, body, as_admin
):
    """It gives a 404 instead of a 403, so nobody can find out which ids exist."""
    if as_admin:
        toggle = client.post("/auth/toggle-admin-demo", headers=other_headers)
        other_headers = {"Authorization": f"Bearer {toggle.json()['access_token']}"}
    before = client.get(f"/auth/{issue_id}", headers=auth_headers).json()

    response = client.request(
        method, f"/auth/{issue_id}{suffix}", json=body, headers=other_headers
    )

    assert response.status_code == 404
    assert client.get(f"/auth/{issue_id}", headers=auth_headers).json() == before


def test_user_cannot_move_an_issue_into_someone_elses_list(
    client, auth_headers, other_headers, other_user, issue_id
):
    """owner_id used to be part of the update model, which allowed this."""
    other = collection_users.find_one({"username": other_user["username"]})

    client.patch(
        f"/auth/{issue_id}", json={"owner_id": str(other["_id"])}, headers=auth_headers
    )

    assert client.get(f"/auth/{issue_id}", headers=auth_headers).status_code == 200
    assert client.get(f"/auth/{issue_id}", headers=other_headers).status_code == 404


### FIELDS ONLY THE SERVER SETS ###


@pytest.mark.parametrize(
    "field, value",
    [
        ("owner_id", UNKNOWN_ID),
        ("created_at", "2000-01-01"),
        ("updated_at", "2000-01-01"),
        ("is_protected", True),
        ("comments", [{"body": "Fake", "author": "Someone else"}]),
        ("id", UNKNOWN_ID),
        ("_id", UNKNOWN_ID),
    ],
)
def test_update_ignores_fields_only_the_server_sets(
    client, auth_headers, issue_id, field, value
):
    before = client.get(f"/auth/{issue_id}", headers=auth_headers).json()

    response = client.patch(
        f"/auth/{issue_id}",
        json={"title": "New title", field: value},
        headers=auth_headers,
    )
    assert response.status_code == 200

    after = client.get(f"/auth/{issue_id}", headers=auth_headers).json()
    assert after == {**before, "title": "New title"}


@pytest.mark.parametrize(
    "field, value",
    [
        ("owner_id", UNKNOWN_ID),
        ("created_at", "2000-01-01"),
        ("updated_at", "2000-01-01"),
        ("comments", [{"body": "Fake", "author": "Someone else"}]),
        ("_id", UNKNOWN_ID),
    ],
)
def test_create_ignores_fields_only_the_server_sets(client, auth_headers, field, value):
    response = client.post(
        "/auth/createIssue",
        json={"title": "t", "description": "d", "status": "Open", field: value},
        headers=auth_headers,
    )

    issue = client.get(f"/auth/{response.json()['id']}", headers=auth_headers).json()
    assert value not in issue.values()


def test_signup_cannot_ask_to_be_admin(sign_up):
    sign_up("pytest_wants_admin", is_admin=True)

    user = collection_users.find_one({"username": "pytest_wants_admin"})
    assert user["is_admin"] is False
