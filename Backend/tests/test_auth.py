"""Tests for signup, login, and password change."""

import uuid
from datetime import datetime, timezone

import pytest
from jose import jwt

import auth
from config.database import collection_issues, collection_users


def test_signup_creates_user_and_seeds_starter_issues(client):
    username = "pytest_" + uuid.uuid4().hex[:10]
    response = client.post(
        "/auth/user", json={"username": username, "password": "testpass123"}
    )

    assert response.status_code == 201
    assert response.json() == {"message": "User created successfully"}

    # Log in and confirm the starter issue set was seeded (10 issues, 3 of
    # which are protected) so a new account never looks empty.
    login = client.post(
        "/auth/token", data={"username": username, "password": "testpass123"}
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    issues = client.get("/auth/", params={"limit": 20}, headers=headers).json()
    assert issues["total"] == 10
    assert sum(1 for i in issues["items"] if i["is_protected"]) == 3

    # cleanup
    user = collection_users.find_one({"username": username})
    collection_issues.delete_many({"owner_id": str(user["_id"])})
    collection_users.delete_one({"_id": user["_id"]})


def test_signup_rejects_duplicate_username(client, test_user):
    response = client.post(
        "/auth/user",
        json={"username": test_user["username"], "password": "anotherpass"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Username already exists"


def test_login_with_correct_credentials_returns_token(client, test_user):
    response = client.post(
        "/auth/token",
        data={"username": test_user["username"], "password": test_user["password"]},
    )
    assert response.status_code == 200
    body = response.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"


def test_login_with_wrong_password_is_rejected(client, test_user):
    response = client.post(
        "/auth/token",
        data={"username": test_user["username"], "password": "not-the-right-password"},
    )
    assert response.status_code == 401


def test_protected_route_requires_token(client):
    response = client.get("/auth/")
    assert response.status_code == 401


def test_change_password_requires_correct_current_password(
    client, test_user, auth_headers
):
    response = client.patch(
        "/auth/me/password",
        json={"current_password": "wrong-password", "new_password": "newpass123"},
        headers=auth_headers,
    )
    # a 401 would make the frontend sign the user out
    assert response.status_code == 400
    assert response.json()["detail"] == "Current password is incorrect"


def test_change_password_updates_credentials(client, test_user, auth_headers):
    response = client.patch(
        "/auth/me/password",
        json={"current_password": test_user["password"], "new_password": "newpass456"},
        headers=auth_headers,
    )
    assert response.status_code == 200

    # old password no longer works, new one does
    old = client.post(
        "/auth/token",
        data={"username": test_user["username"], "password": test_user["password"]},
    )
    assert old.status_code == 401

    new = client.post(
        "/auth/token",
        data={"username": test_user["username"], "password": "newpass456"},
    )
    assert new.status_code == 200


### SIGN UP ###


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"username": "someone"},
        {"password": "testpass123"},
        {"username": "", "password": "testpass123"},
        {"username": "someone", "password": "abc"},
        {"username": {"$ne": None}, "password": "testpass123"},
    ],
    ids=[
        "empty request",
        "no password",
        "no username",
        "blank username",
        "3 character password",
        "mongodb operator",
    ],
)
def test_signup_rejects_bad_details(client, body):
    assert client.post("/auth/user", json=body).status_code == 422


@pytest.mark.parametrize(
    "ending",
    [" with spaces", "名前🎉", 'o\'brien "quoted"', '{"$ne": null}', "<b>bold</b>"],
    ids=["spaces", "unicode", "quotes", "mongodb operator", "html"],
)
def test_unusual_usernames_work(client, sign_up, ending):
    user = {"username": uuid.uuid4().hex[:10] + ending, "password": "testpass123"}

    assert sign_up(**user).status_code == 201
    assert client.post("/auth/token", data=user).status_code == 200


@pytest.mark.parametrize(
    "password",
    ["four", " spaces inside and out ", "pässwörd🔑", "x" * 100],
    ids=["4 characters", "spaces", "unicode", "100 characters"],
)
def test_unusual_passwords_work(client, sign_up, password):
    user = {"username": "pytest_" + uuid.uuid4().hex[:10], "password": password}

    assert sign_up(**user).status_code == 201
    assert client.post("/auth/token", data=user).status_code == 200


def test_password_is_only_stored_as_a_hash(test_user):
    saved = collection_users.find_one({"username": test_user["username"]})

    assert test_user["password"] not in str(saved)
    assert auth.bcrypt_context.verify(test_user["password"], saved["hashed_pass"])


def test_same_password_gets_a_different_hash_each_time(test_user, other_user):
    hashes = {
        collection_users.find_one({"username": user["username"]})["hashed_pass"]
        for user in (test_user, other_user)
    }
    assert len(hashes) == 2


### LOG IN ###


@pytest.mark.parametrize(
    "form",
    [{}, {"username": "someone"}, {"password": "testpass123"}],
    ids=["empty request", "no password", "no username"],
)
def test_login_needs_a_username_and_password(client, form):
    assert client.post("/auth/token", data=form).status_code == 422


@pytest.mark.parametrize(
    "guess",
    ["TESTPASS123", "testpass12", "testpass123 "],
    ids=["case", "short", "space"],
)
def test_login_needs_the_exact_password(client, test_user, guess):
    login = client.post("/auth/token", data={**test_user, "password": guess})
    assert login.status_code == 401


def test_failed_login_does_not_say_what_was_wrong(client, test_user):
    """Otherwise anyone could find out which usernames exist."""
    wrong_password = client.post("/auth/token", data={**test_user, "password": "nope"})
    no_such_user = client.post("/auth/token", data={**test_user, "username": "nobody"})

    assert wrong_password.status_code == no_such_user.status_code == 401
    assert wrong_password.json() == no_such_user.json()


def test_token_lasts_20_minutes(auth_headers):
    claims = jwt.get_unverified_claims(auth_headers["Authorization"].split()[1])
    seconds_left = claims["exp"] - datetime.now(timezone.utc).timestamp()
    assert 19 * 60 < seconds_left <= 20 * 60


def test_login_returns_the_id_that_owns_the_issues(client, test_user):
    login = client.post("/auth/token", data=test_user).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    issues = client.get("/auth/", headers=headers).json()["items"]
    assert {issue["owner_id"] for issue in issues} == {login["user_id"]}


def test_login_refills_an_account_with_no_issues(client, test_user, auth_headers):
    user = collection_users.find_one({"username": test_user["username"]})
    collection_issues.delete_many({"owner_id": str(user["_id"])})

    client.post("/auth/token", data=test_user)

    assert client.get("/auth/", headers=auth_headers).json()["total"] == 10


def test_login_does_not_bring_back_deleted_issues(
    client, test_user, auth_headers, issue_id
):
    client.delete(f"/auth/{issue_id}", headers=auth_headers)

    client.post("/auth/token", data=test_user)

    assert client.get("/auth/", headers=auth_headers).json()["total"] == 10
    assert client.get(f"/auth/{issue_id}", headers=auth_headers).status_code == 404


### CHANGE PASSWORD ###


@pytest.mark.parametrize("new_password", ["", "abc"], ids=["blank", "3 characters"])
def test_new_password_cannot_be_too_short(
    client, test_user, auth_headers, new_password
):
    response = client.patch(
        "/auth/me/password",
        json={
            "current_password": test_user["password"],
            "new_password": new_password,
        },
        headers=auth_headers,
    )

    assert response.status_code == 400
    # the old password still works
    assert client.post("/auth/token", data=test_user).status_code == 200


@pytest.mark.parametrize(
    "body",
    [{}, {"current_password": "testpass123"}, {"new_password": "newpass456"}],
    ids=["empty request", "no new password", "no current password"],
)
def test_change_password_needs_both_passwords(client, auth_headers, body):
    response = client.patch("/auth/me/password", json=body, headers=auth_headers)
    assert response.status_code == 422


def test_change_password_only_affects_your_own_account(
    client, test_user, other_user, auth_headers
):
    client.patch(
        "/auth/me/password",
        json={"current_password": test_user["password"], "new_password": "newpass456"},
        headers=auth_headers,
    )

    assert client.post("/auth/token", data=other_user).status_code == 200


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("POST", "/auth/toggle-admin-demo", None),
        (
            "PATCH",
            "/auth/me/password",
            {"current_password": "testpass123", "new_password": "newpass456"},
        ),
    ],
    ids=["admin switch", "change password"],
)
def test_deleted_account_cannot_be_changed(
    client, test_user, auth_headers, method, path, body
):
    """A token keeps working until it expires, even if its account is gone."""
    user = collection_users.find_one({"username": test_user["username"]})
    collection_issues.delete_many({"owner_id": str(user["_id"])})
    collection_users.delete_one({"_id": user["_id"]})

    response = client.request(method, path, json=body, headers=auth_headers)
    assert response.status_code == 404
