"""Tests for the counts behind the stats page."""

import pytest

from config.database import collection_issues, collection_users

STATUS_COUNTS = {"Open": "open", "In Progress": "in_progress", "Closed": "closed"}
PRIORITY_COUNTS = {"High": "high", "Medium": "medium", "Low": "low"}


def _stats(client, headers):
    return client.get("/auth/stats", headers=headers).json()


def _create(client, headers, status, priority):
    response = client.post(
        "/auth/createIssue",
        json={
            "title": "Counted",
            "description": "d",
            "status": status,
            "priority": priority,
        },
        headers=headers,
    )
    return response.json()["id"]


def test_stats_for_a_new_account(client, auth_headers):
    assert _stats(client, auth_headers) == {
        "total": 10,
        "open": 7,
        "in_progress": 1,
        "closed": 2,
        "high": 4,
        "medium": 3,
        "low": 3,
    }


@pytest.mark.parametrize("priority", PRIORITY_COUNTS)
@pytest.mark.parametrize("status", STATUS_COUNTS)
def test_new_issue_is_counted_once(client, auth_headers, status, priority):
    expected = _stats(client, auth_headers)
    for count in ("total", STATUS_COUNTS[status], PRIORITY_COUNTS[priority]):
        expected[count] += 1

    _create(client, auth_headers, status, priority)

    assert _stats(client, auth_headers) == expected


@pytest.mark.parametrize(
    "old, new",
    [("Open", "In Progress"), ("In Progress", "Closed"), ("Closed", "Open")],
)
def test_changing_the_status_moves_the_count(client, auth_headers, old, new):
    issue_id = _create(client, auth_headers, old, "Low")
    expected = _stats(client, auth_headers)
    expected[STATUS_COUNTS[old]] -= 1
    expected[STATUS_COUNTS[new]] += 1

    client.patch(f"/auth/{issue_id}", json={"status": new}, headers=auth_headers)

    assert _stats(client, auth_headers) == expected


def test_deleted_issue_is_no_longer_counted(client, auth_headers):
    before = _stats(client, auth_headers)
    issue_id = _create(client, auth_headers, "Open", "High")

    client.delete(f"/auth/{issue_id}", headers=auth_headers)

    assert _stats(client, auth_headers) == before


def test_unknown_status_only_counts_in_the_total(client, auth_headers):
    before = _stats(client, auth_headers)

    _create(client, auth_headers, "Blocked", "Urgent")

    assert _stats(client, auth_headers) == {**before, "total": before["total"] + 1}


def test_stats_leave_out_other_users(client, auth_headers, other_headers):
    before = _stats(client, auth_headers)

    _create(client, other_headers, "Open", "High")

    assert _stats(client, auth_headers) == before


def test_stats_are_zero_with_no_issues(client, test_user, auth_headers):
    user = collection_users.find_one({"username": test_user["username"]})
    collection_issues.delete_many({"owner_id": str(user["_id"])})

    stats = _stats(client, auth_headers)

    assert set(stats) == {
        "total",
        *STATUS_COUNTS.values(),
        *PRIORITY_COUNTS.values(),
    }
    assert set(stats.values()) == {0}
