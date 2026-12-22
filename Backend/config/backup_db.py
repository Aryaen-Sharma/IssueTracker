"""Backup for when MongoDB can't be reached: each collection is a JSON text file.

It only has the collection methods this app calls. The files go in the temp
folder because that's the only place Vercel lets the API write to. Vercel
clears it whenever the server restarts, so anything saved here is temporary.
"""

import tempfile
from pathlib import Path
from types import SimpleNamespace

from bson import ObjectId, json_util


def _matches(doc: dict, query: dict) -> bool:
    return all(doc.get(field) == value for field, value in query.items())


def _sum_value(rule, doc: dict):
    """What one document adds to a $sum: a plain number, or
    {"$cond": [{"$eq": ["$field", value]}, if_equal, if_not]}.
    """
    if not isinstance(rule, dict):
        return rule
    condition, if_equal, if_not = rule["$cond"]
    field, value = condition["$eq"]
    return if_equal if doc.get(field.removeprefix("$")) == value else if_not


class Results:
    """Search results that chain like a pymongo cursor: .sort().skip().limit()"""

    def __init__(self, docs: list[dict]):
        self.docs = docs

    def __iter__(self):
        return iter(self.docs)

    def sort(self, keys):
        # Python's sort is stable, so sorting by the last key first leaves
        # the first key in charge and the others as tiebreakers.
        for field, direction in reversed(keys):
            self.docs.sort(key=lambda doc: doc[field], reverse=direction == -1)
        return self

    def skip(self, count):
        self.docs = self.docs[count:]
        return self

    def limit(self, count):
        if count:  # 0 means no limit
            self.docs = self.docs[:count]
        return self


class BackupCollection:
    def __init__(self, name: str):
        self.path = Path(tempfile.gettempdir()) / f"{name}.json"

    def _load(self) -> list[dict]:
        if not self.path.exists():
            return []
        return json_util.loads(self.path.read_text())

    def _save(self, docs: list[dict]):
        self.path.write_text(json_util.dumps(docs, indent=2))

    def find(self, query):
        return Results([doc for doc in self._load() if _matches(doc, query)])

    def find_one(self, query):
        return next(iter(self.find(query)), None)

    def count_documents(self, query):
        return len(self.find(query).docs)

    def aggregate(self, pipeline):
        """Covers the one pipeline in the app (get_stats): a $match, then a
        $group that adds everything up into a single row.
        """
        docs = self.find(pipeline[0]["$match"]).docs
        if not docs:
            return []
        totals = {k: v["$sum"] for k, v in pipeline[1]["$group"].items() if k != "_id"}
        return [
            {
                name: sum(_sum_value(rule, doc) for doc in docs)
                for name, rule in totals.items()
            }
        ]

    def insert_many(self, docs):
        docs = [{"_id": ObjectId(), **doc} for doc in docs]
        self._save(self._load() + docs)
        return SimpleNamespace(
            acknowledged=True, inserted_ids=[doc["_id"] for doc in docs]
        )

    def insert_one(self, doc):
        inserted_id = self.insert_many([doc]).inserted_ids[0]
        return SimpleNamespace(acknowledged=True, inserted_id=inserted_id)

    def find_one_and_update(self, query, update, return_document=True):
        """Always returns the updated document, like return_document=True."""
        docs = self._load()
        for doc in docs:
            if _matches(doc, query):
                doc.update(update.get("$set", {}))
                for field, item in update.get("$push", {}).items():
                    doc.setdefault(field, []).append(item)
                self._save(docs)
                return doc
        return None

    update_one = find_one_and_update

    def delete_many(self, query):
        docs = self._load()
        kept = [doc for doc in docs if not _matches(doc, query)]
        self._save(kept)
        return SimpleNamespace(deleted_count=len(docs) - len(kept))

    def delete_one(self, query):
        doc = self.find_one(query)
        if doc is None:
            return SimpleNamespace(deleted_count=0)
        return self.delete_many({"_id": doc["_id"]})
