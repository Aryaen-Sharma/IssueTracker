import os

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from config.backup_db import BackupCollection

load_dotenv()

ATLAS_URI = (
    "mongodb+srv://"
    + os.getenv("MONGO_USER", "")
    + ":"
    + os.getenv("MONGO_PASS", "")
    + "@issuetrackerdb.oykuy3e.mongodb.net/?appName=IssueTrackerDB"
)
LOCAL_URI = os.getenv("MONGO_LOCAL_URI", "mongodb://localhost:27017")

# Tests set MONGO_DB_NAME to a separate database (e.g. issue_tracker_test_db)
# so automated runs never touch real data.
DB_NAME = os.getenv("MONGO_DB_NAME", "issue_tracker_db")


def _connect() -> MongoClient | None:
    """Connect to MongoDB Atlas. Locally, fall back to a local MongoDB
    instance if Atlas is unreachable (e.g. DNS failure, no internet, bad
    credentials), so the app still runs for local development without a
    cloud connection. Returns None if there's no MongoDB at all, which
    happens in production when Atlas pauses the free cluster (30 days
    without a connection). The app then runs on the backup files below.
    """
    try:
        client = MongoClient(ATLAS_URI, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")
        print("[database] Connected to MongoDB Atlas.")
        return client
    except PyMongoError as exc:
        print(
            f"[database] Atlas connection failed ({exc.__class__.__name__}: {exc}); "
            f"trying local fallback at {LOCAL_URI}."
        )

    if os.getenv("VERCEL"):
        # There's no local MongoDB on Vercel, so don't wait for one.
        print(
            "[database] Resume the cluster in Atlas if it's paused. Otherwise "
            "check MONGO_USER/MONGO_PASS in the Vercel project's environment "
            "variables and the Atlas IP access list."
        )
        return None

    try:
        client = MongoClient(LOCAL_URI, serverSelectionTimeoutMS=3000)
        client.admin.command("ping")
        print("[database] Connected to local MongoDB.")
        return client
    except PyMongoError as exc:
        print(f"[database] Local MongoDB failed too ({exc.__class__.__name__}).")
        return None


client = _connect()
USING_BACKUP = client is None

if USING_BACKUP:
    # shortcut: stays on the backup until the server restarts, even if Atlas
    # comes back first. Retry Atlas here if this ever holds data that matters.
    print("[database] Using the temporary backup files.")
    collection_issues = BackupCollection(f"{DB_NAME}.Issues_List")
    collection_users = BackupCollection(f"{DB_NAME}.Users")
else:
    db = client[DB_NAME]
    collection_issues = db["Issues_List"]
    collection_users = db["Users"]
