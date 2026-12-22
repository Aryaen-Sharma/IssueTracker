"""Tests for which database the app picks when it starts: Atlas first, then a
local MongoDB (never on Vercel), then the backup files.
"""

import pytest
from pymongo.errors import ServerSelectionTimeoutError

from config import database

ATLAS = database.ATLAS_URI
LOCAL = database.LOCAL_URI


@pytest.mark.parametrize(
    "running, on_vercel, picked, tried",
    [
        ([ATLAS, LOCAL], False, ATLAS, [ATLAS]),
        ([LOCAL], False, LOCAL, [ATLAS, LOCAL]),
        ([], False, None, [ATLAS, LOCAL]),
        ([ATLAS], True, ATLAS, [ATLAS]),
        ([LOCAL], True, None, [ATLAS]),
        ([], True, None, [ATLAS]),
    ],
    ids=[
        "atlas is up",
        "atlas is down",
        "both are down",
        "vercel, atlas is up",
        "vercel, only local is up",
        "vercel, atlas is down",
    ],
)
def test_startup_picks_the_right_database(
    monkeypatch, running, on_vercel, picked, tried
):
    attempts = []

    class FakeMongoClient:
        def __init__(self, uri, **options):
            self.uri = uri
            self.admin = self
            attempts.append(uri)

        def command(self, name):
            if self.uri not in running:
                raise ServerSelectionTimeoutError("not running")

    monkeypatch.setattr(database, "MongoClient", FakeMongoClient)
    monkeypatch.setenv("VERCEL", "1" if on_vercel else "")

    client = database._connect()

    assert (client.uri if client else None) == picked
    assert attempts == tried


@pytest.mark.parametrize("using_backup, answer", [(True, "backup"), (False, "mongodb")])
def test_health_says_which_database_is_in_use(
    client, monkeypatch, using_backup, answer
):
    monkeypatch.setattr("routes.route.USING_BACKUP", using_backup)

    assert client.get("/auth/health").json() == {"database": answer}
