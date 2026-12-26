"""Tests for issue CRUD, pagination, comments, and stats."""

from datetime import date

import pytest
from bson import ObjectId

from config.database import collection_issues, collection_users

UNKNOWN_ID = "64b7f9f9f9f9f9f9f9f9f9f9"


def test_create_and_fetch_issue(client, auth_headers):
    create = client.post(
        "/auth/createIssue",
        json={
            "title": "Fix flaky test",
            "description": "test_login sometimes fails locally",
            "status": "Open",
            "priority": "High",
            "labels": ["backend", "testing"],
            "due_date": "2026-12-01",
            "assignee": "Jordan",
        },
        headers=auth_headers,
    )
    assert create.status_code == 201
    issue_id = create.json()["id"]

    fetched = client.get(f"/auth/{issue_id}", headers=auth_headers)
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["title"] == "Fix flaky test"
    assert body["labels"] == ["backend", "testing"]
    assert body["due_date"] == "2026-12-01"
    assert body["assignee"] == "Jordan"
    assert body["is_protected"] is False


def test_update_issue_fields(client, auth_headers):
    create = client.post(
        "/auth/createIssue",
        json={
            "title": "Original title",
            "description": "d",
            "status": "Open",
            "priority": "Low",
        },
        headers=auth_headers,
    )
    issue_id = create.json()["id"]

    update = client.patch(
        f"/auth/{issue_id}",
        json={"status": "Closed", "priority": "High", "assignee": "Alex"},
        headers=auth_headers,
    )
    assert update.status_code == 200

    fetched = client.get(f"/auth/{issue_id}", headers=auth_headers).json()
    assert fetched["status"] == "Closed"
    assert fetched["priority"] == "High"
    assert fetched["assignee"] == "Alex"
    # untouched fields are unchanged
    assert fetched["title"] == "Original title"


def test_delete_issue_removes_it(client, auth_headers):
    create = client.post(
        "/auth/createIssue",
        json={
            "title": "Temp issue",
            "description": "d",
            "status": "Open",
            "priority": "Low",
        },
        headers=auth_headers,
    )
    issue_id = create.json()["id"]

    delete = client.delete(f"/auth/{issue_id}", headers=auth_headers)
    assert delete.status_code == 200

    fetched = client.get(f"/auth/{issue_id}", headers=auth_headers)
    assert fetched.status_code == 404


def test_get_issue_not_found_returns_404(client, auth_headers):
    response = client.get("/auth/64b7f9f9f9f9f9f9f9f9f9f9", headers=auth_headers)
    assert response.status_code == 404


def test_get_issue_invalid_id_returns_400(client, auth_headers):
    response = client.get("/auth/not-a-valid-object-id", headers=auth_headers)
    assert response.status_code == 400


def test_pagination_respects_skip_and_limit(client, auth_headers):
    # the account already has 10 seeded issues; fetch in two pages of 4
    page1 = client.get(
        "/auth/", params={"skip": 0, "limit": 4}, headers=auth_headers
    ).json()
    page2 = client.get(
        "/auth/", params={"skip": 4, "limit": 4}, headers=auth_headers
    ).json()

    assert page1["total"] == 10
    assert len(page1["items"]) == 4
    assert len(page2["items"]) == 4
    # pages shouldn't overlap
    page1_ids = {item["id"] for item in page1["items"]}
    page2_ids = {item["id"] for item in page2["items"]}
    assert page1_ids.isdisjoint(page2_ids)


def test_add_comment_to_issue(client, auth_headers):
    create = client.post(
        "/auth/createIssue",
        json={
            "title": "Needs discussion",
            "description": "d",
            "status": "Open",
            "priority": "Medium",
        },
        headers=auth_headers,
    )
    issue_id = create.json()["id"]

    comment = client.post(
        f"/auth/{issue_id}/comments",
        json={"body": "Looks good to me"},
        headers=auth_headers,
    )
    assert comment.status_code == 201
    assert len(comment.json()["comments"]) == 1
    assert comment.json()["comments"][0]["body"] == "Looks good to me"


def test_stats_reflects_seeded_issues(client, auth_headers):
    stats = client.get("/auth/stats", headers=auth_headers)
    assert stats.status_code == 200
    body = stats.json()
    assert body["total"] == 10
    assert body["open"] + body["in_progress"] + body["closed"] == 10
    assert body["high"] + body["medium"] + body["low"] == 10


def test_users_cannot_see_each_others_issues(client, auth_headers):
    """Each account's issues are scoped by owner_id — a second account
    should never see the first account's data."""
    import uuid

    other_username = "pytest_" + uuid.uuid4().hex[:10]
    client.post(
        "/auth/user", json={"username": other_username, "password": "testpass123"}
    )
    other_login = client.post(
        "/auth/token", data={"username": other_username, "password": "testpass123"}
    )
    other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}

    mine = client.get("/auth/", params={"limit": 20}, headers=auth_headers).json()
    theirs = client.get("/auth/", params={"limit": 20}, headers=other_headers).json()

    mine_ids = {item["id"] for item in mine["items"]}
    their_ids = {item["id"] for item in theirs["items"]}
    assert mine_ids.isdisjoint(their_ids)

    # cleanup the second account
    user = collection_users.find_one({"username": other_username})
    collection_issues.delete_many({"owner_id": str(user["_id"])})
    collection_users.delete_one({"_id": user["_id"]})


def _get(client, headers, issue_id):
    return client.get(f"/auth/{issue_id}", headers=headers).json()


### CREATE ###


def test_new_issue_fills_in_the_optional_fields(client, auth_headers):
    create = client.post(
        "/auth/createIssue",
        json={"title": "Short", "description": "d", "status": "Open"},
        headers=auth_headers,
    )

    issue = _get(client, auth_headers, create.json()["id"])
    today = date.today().isoformat()
    del issue["id"], issue["owner_id"]
    assert issue == {
        "title": "Short",
        "description": "d",
        "status": "Open",
        "priority": "Medium",
        "labels": [],
        "due_date": None,
        "assignee": None,
        "is_protected": False,
        "created_at": today,
        "updated_at": today,
        "comments": [],
    }


@pytest.mark.parametrize("missing", ["title", "description", "status"])
def test_new_issue_needs_the_basics(client, auth_headers, missing):
    issue = {"title": "t", "description": "d", "status": "Open"}
    del issue[missing]

    response = client.post("/auth/createIssue", json=issue, headers=auth_headers)

    assert response.status_code == 422
    assert client.get("/auth/", headers=auth_headers).json()["total"] == 10


WRONG_TYPES = pytest.mark.parametrize(
    "field, value",
    [("title", 5), ("status", ["Open"]), ("labels", "bug"), ("due_date", 20270131)],
    ids=["number title", "list status", "text labels", "number date"],
)


@WRONG_TYPES
def test_new_issue_rejects_wrong_types(client, auth_headers, field, value):
    issue = {"title": "t", "description": "d", "status": "Open", field: value}

    response = client.post("/auth/createIssue", json=issue, headers=auth_headers)
    assert response.status_code == 422


### UPDATE ###


@WRONG_TYPES
def test_update_rejects_wrong_types(client, auth_headers, issue_id, field, value):
    before = _get(client, auth_headers, issue_id)

    response = client.patch(
        f"/auth/{issue_id}", json={field: value}, headers=auth_headers
    )

    assert response.status_code == 422
    assert _get(client, auth_headers, issue_id) == before


@pytest.mark.parametrize(
    "field, value",
    [
        ("title", "New title"),
        ("description", "New description"),
        ("status", "In Progress"),
        ("priority", "High"),
        ("labels", ["bug", "api"]),
        ("due_date", "2027-01-31"),
        ("assignee", "Sam"),
    ],
)
def test_updating_one_field_leaves_the_rest_alone(
    client, auth_headers, issue_id, field, value
):
    before = _get(client, auth_headers, issue_id)

    client.patch(f"/auth/{issue_id}", json={field: value}, headers=auth_headers)

    assert _get(client, auth_headers, issue_id) == {**before, field: value}


@pytest.mark.parametrize(
    "field, value, empty",
    [
        ("labels", ["bug"], []),
        ("due_date", "2027-01-31", None),
        ("assignee", "Sam", None),
    ],
)
def test_optional_fields_can_be_cleared(
    client, auth_headers, issue_id, field, value, empty
):
    for new_value in (value, empty):
        client.patch(f"/auth/{issue_id}", json={field: new_value}, headers=auth_headers)
        assert _get(client, auth_headers, issue_id)[field] == new_value


@pytest.mark.parametrize(
    "text",
    [
        "  spaces at both ends  ",
        "line one\nline two\ttabbed",
        "café 名前 العربية 🐛",
        "\"double\" and 'single' quotes",
        "<script>alert('hi')</script>",
        '{"$set": {"owner_id": "me"}}',
        "a" * 10_000,
    ],
    ids=["spaces", "lines", "unicode", "quotes", "html", "mongodb operator", "long"],
)
def test_text_is_saved_exactly(client, auth_headers, issue_id, text):
    fields = {"title": text, "description": text, "assignee": text, "labels": [text]}
    before = _get(client, auth_headers, issue_id)

    client.patch(f"/auth/{issue_id}", json=fields, headers=auth_headers)

    assert _get(client, auth_headers, issue_id) == {**before, **fields}


def test_empty_update_changes_nothing(client, auth_headers, issue_id):
    before = _get(client, auth_headers, issue_id)

    response = client.patch(f"/auth/{issue_id}", json={}, headers=auth_headers)

    assert response.status_code == 200
    assert _get(client, auth_headers, issue_id) == before


def test_unknown_fields_are_not_saved(client, auth_headers, issue_id):
    client.patch(f"/auth/{issue_id}", json={"colour": "red"}, headers=auth_headers)

    assert "colour" not in collection_issues.find_one({"_id": ObjectId(issue_id)})


def test_update_changes_the_updated_date_only(client, auth_headers, issue_id):
    collection_issues.update_one(
        {"_id": ObjectId(issue_id)},
        {"$set": {"created_at": "2025-01-01", "updated_at": "2025-01-01"}},
    )

    client.patch(f"/auth/{issue_id}", json={"title": "New"}, headers=auth_headers)

    issue = _get(client, auth_headers, issue_id)
    assert issue["created_at"] == "2025-01-01"
    assert issue["updated_at"] == date.today().isoformat()


### DELETE ###


def test_deleting_one_issue_leaves_the_others(client, auth_headers, issue_id):
    client.delete(f"/auth/{issue_id}", headers=auth_headers)

    left = client.get("/auth/", headers=auth_headers).json()
    assert left["total"] == len(left["items"]) == 10


def test_deleting_twice_is_a_404(client, auth_headers, issue_id):
    first = client.delete(f"/auth/{issue_id}", headers=auth_headers)
    second = client.delete(f"/auth/{issue_id}", headers=auth_headers)

    assert (first.status_code, second.status_code) == (200, 404)


### BAD IDS ###


EVERY_ACTION = pytest.mark.parametrize(
    "method, suffix, body",
    [
        ("GET", "", None),
        ("PATCH", "", {"title": "t"}),
        ("DELETE", "", None),
        ("POST", "/comments", {"body": "b"}),
    ],
    ids=["read", "edit", "delete", "comment"],
)


@EVERY_ACTION
def test_malformed_id_is_a_400(client, auth_headers, method, suffix, body):
    response = client.request(
        method, f"/auth/not-an-id{suffix}", json=body, headers=auth_headers
    )
    assert response.status_code == 400


@EVERY_ACTION
def test_unknown_id_is_a_404(client, auth_headers, method, suffix, body):
    response = client.request(
        method, f"/auth/{UNKNOWN_ID}{suffix}", json=body, headers=auth_headers
    )
    assert response.status_code == 404


@pytest.mark.parametrize("bad_id", [UNKNOWN_ID[:-1], UNKNOWN_ID + "9", "z" * 24])
def test_id_has_to_be_24_hex_characters(client, auth_headers, bad_id):
    response = client.get(f"/auth/{bad_id}", headers=auth_headers)
    assert response.status_code == 400


### PAGES AND ORDER ###


@pytest.mark.parametrize(
    "skip, limit, expected",
    [(0, 1, 1), (0, 10, 10), (0, 100, 10), (8, 5, 2), (10, 5, 0)],
    ids=["one issue", "all", "bigger than the list", "last page", "past the end"],
)
def test_page_has_the_right_number_of_issues(
    client, auth_headers, skip, limit, expected
):
    page = client.get(
        "/auth/", params={"skip": skip, "limit": limit}, headers=auth_headers
    ).json()

    assert len(page["items"]) == expected
    assert (page["total"], page["skip"], page["limit"]) == (10, skip, limit)


@pytest.mark.parametrize("page_size", [1, 3, 5])
def test_paging_through_shows_every_issue_once(client, auth_headers, page_size):
    """The sample issues all share a date, so this also checks ties stay put."""
    seen = []
    for skip in range(0, 10, page_size):
        page = client.get(
            "/auth/", params={"skip": skip, "limit": page_size}, headers=auth_headers
        ).json()
        seen += [issue["id"] for issue in page["items"]]

    assert len(seen) == len(set(seen)) == 10


def test_page_is_20_issues_by_default_and_0_means_all(client, auth_headers):
    issue = {"title": "One more", "description": "d", "status": "Open"}
    for _ in range(15):
        client.post("/auth/createIssue", json=issue, headers=auth_headers)

    page = client.get("/auth/", headers=auth_headers).json()
    assert (page["total"], len(page["items"])) == (25, 20)

    # the dashboard loads everything this way
    everything = client.get("/auth/", params={"limit": 0}, headers=auth_headers).json()
    assert len(everything["items"]) == 25


@pytest.mark.parametrize("params", [{"skip": -1}, {"limit": -1}, {"skip": "two"}])
def test_bad_page_is_rejected(client, auth_headers, params):
    response = client.get("/auth/", params=params, headers=auth_headers)
    assert response.status_code == 422


def test_newest_issue_comes_first(client, auth_headers, issue_id):
    items = client.get("/auth/", headers=auth_headers).json()["items"]
    assert items[0]["id"] == issue_id


def test_oldest_issue_comes_last(client, auth_headers, issue_id):
    collection_issues.update_one(
        {"_id": ObjectId(issue_id)}, {"$set": {"created_at": "2020-01-01"}}
    )

    items = client.get("/auth/", headers=auth_headers).json()["items"]
    assert items[-1]["id"] == issue_id
