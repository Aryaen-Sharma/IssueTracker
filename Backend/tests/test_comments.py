"""Tests for comments on an issue."""

from datetime import datetime, timedelta, timezone

import pytest


def _comment(client, headers, issue_id, **body):
    return client.post(f"/auth/{issue_id}/comments", json=body, headers=headers)


def test_comment_author_is_the_logged_in_user(
    client, test_user, auth_headers, issue_id
):
    response = _comment(
        client, auth_headers, issue_id, body="Hi", author="Someone else"
    )

    assert response.json()["comments"][0]["author"] == test_user["username"]


def test_comment_time_comes_from_the_server(client, auth_headers, issue_id):
    response = _comment(
        client, auth_headers, issue_id, body="Hi", created_at="2000-01-01T00:00:00"
    )

    posted = datetime.fromisoformat(response.json()["comments"][0]["created_at"])
    assert datetime.now(timezone.utc) - posted < timedelta(minutes=1)


def test_comments_stay_in_order(client, auth_headers, issue_id):
    for body in ("first", "second", "third"):
        _comment(client, auth_headers, issue_id, body=body)

    issue = client.get(f"/auth/{issue_id}", headers=auth_headers).json()
    assert [c["body"] for c in issue["comments"]] == ["first", "second", "third"]


def test_comment_only_goes_on_its_own_issue(client, auth_headers, issue_id):
    _comment(client, auth_headers, issue_id, body="Just here")

    issues = client.get("/auth/", headers=auth_headers).json()["items"]
    assert {i["id"] for i in issues if i["comments"]} == {issue_id}


def test_editing_an_issue_keeps_its_comments(client, auth_headers, issue_id):
    _comment(client, auth_headers, issue_id, body="Keep me")

    client.patch(f"/auth/{issue_id}", json={"title": "Edited"}, headers=auth_headers)

    issue = client.get(f"/auth/{issue_id}", headers=auth_headers).json()
    assert issue["title"] == "Edited"
    assert [c["body"] for c in issue["comments"]] == ["Keep me"]


@pytest.mark.parametrize(
    "text",
    ["line one\nline two", "🐛 café 名前", "<b>bold</b>", '{"$set": {}}'],
    ids=["two lines", "unicode", "html", "mongodb operator"],
)
def test_comment_text_is_saved_exactly(client, auth_headers, issue_id, text):
    _comment(client, auth_headers, issue_id, body=text)

    issue = client.get(f"/auth/{issue_id}", headers=auth_headers).json()
    assert issue["comments"][0]["body"] == text


@pytest.mark.parametrize(
    "body", [{}, {"body": None}, {"body": 5}], ids=["missing", "null", "number"]
)
def test_comment_needs_text(client, auth_headers, issue_id, body):
    assert _comment(client, auth_headers, issue_id, **body).status_code == 422

    issue = client.get(f"/auth/{issue_id}", headers=auth_headers).json()
    assert issue["comments"] == []
