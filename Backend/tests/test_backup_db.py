"""Tests for the JSON-file backup on its own. CI also runs the whole suite on it,
which checks that the routes behave the same as they do on MongoDB.
"""

import json
import tempfile

import pytest
from bson import ObjectId

from config.backup_db import BackupCollection


@pytest.fixture
def pets(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    collection = BackupCollection("test_db.Pets")
    collection.insert_many(
        [
            {"name": "Rex", "kind": "dog", "age": 3},
            {"name": "Milo", "kind": "cat", "age": 5},
            {"name": "Luna", "kind": "cat", "age": 2},
        ]
    )
    return collection


def _names(results):
    return [pet["name"] for pet in results]


def test_new_collection_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    empty = BackupCollection("test_db.Nothing")

    assert empty.find_one({}) is None
    assert empty.count_documents({}) == 0


def test_data_is_still_there_after_reopening(pets):
    assert _names(BackupCollection("test_db.Pets").find({})) == ["Rex", "Milo", "Luna"]


def test_each_collection_has_its_own_file(pets):
    BackupCollection("test_db.Toys").insert_one({"name": "Ball"})

    assert pets.count_documents({}) == 3


def test_file_is_readable_text(pets):
    saved = json.loads(pets.path.read_text())

    assert _names(saved) == ["Rex", "Milo", "Luna"]


@pytest.mark.parametrize(
    "query, expected",
    [
        ({}, ["Rex", "Milo", "Luna"]),
        ({"kind": "cat"}, ["Milo", "Luna"]),
        ({"kind": "cat", "age": 2}, ["Luna"]),
        ({"kind": "bird"}, []),
        ({"colour": "brown"}, []),
    ],
    ids=["everything", "one field", "two fields", "no match", "unknown field"],
)
def test_find(pets, query, expected):
    assert _names(pets.find(query)) == expected
    assert pets.count_documents(query) == len(expected)


@pytest.mark.parametrize(
    "keys, expected",
    [
        ([("age", 1)], ["Luna", "Rex", "Milo"]),
        ([("age", -1)], ["Milo", "Rex", "Luna"]),
        ([("kind", 1), ("age", 1)], ["Luna", "Milo", "Rex"]),
        ([("kind", -1), ("age", -1)], ["Rex", "Milo", "Luna"]),
    ],
    ids=["ascending", "descending", "two keys", "two keys descending"],
)
def test_sort(pets, keys, expected):
    assert _names(pets.find({}).sort(keys)) == expected


@pytest.mark.parametrize(
    "skip, limit, expected",
    [
        (0, 2, ["Rex", "Milo"]),
        (1, 1, ["Milo"]),
        (2, 5, ["Luna"]),
        (3, 5, []),
        (0, 0, ["Rex", "Milo", "Luna"]),
    ],
    ids=["first page", "middle", "short last page", "past the end", "0 is no limit"],
)
def test_skip_and_limit(pets, skip, limit, expected):
    assert _names(pets.find({}).skip(skip).limit(limit)) == expected


def test_insert_makes_an_id(pets):
    new_id = pets.insert_one({"name": "Kiwi"}).inserted_id

    assert isinstance(new_id, ObjectId)
    assert pets.find_one({"_id": new_id})["name"] == "Kiwi"


def test_insert_keeps_an_id_it_is_given(pets):
    given = ObjectId()

    assert pets.insert_one({"_id": given, "name": "Kiwi"}).inserted_id == given


def test_set_changes_only_the_matching_document(pets):
    updated = pets.find_one_and_update({"name": "Milo"}, {"$set": {"age": 6}})

    assert updated["age"] == 6
    assert [pet["age"] for pet in pets.find({})] == [3, 6, 2]


def test_push_starts_a_list_and_then_adds_to_it(pets):
    pets.update_one({"name": "Rex"}, {"$push": {"toys": "ball"}})
    pets.update_one({"name": "Rex"}, {"$push": {"toys": "bone"}})

    assert pets.find_one({"name": "Rex"})["toys"] == ["ball", "bone"]


def test_update_with_no_match_changes_nothing(pets):
    before = pets.path.read_text()

    assert pets.find_one_and_update({"name": "Nobody"}, {"$set": {"age": 1}}) is None
    assert pets.path.read_text() == before


def test_delete_one_removes_only_the_first_match(pets):
    assert pets.delete_one({"kind": "cat"}).deleted_count == 1
    assert _names(pets.find({})) == ["Rex", "Luna"]


def test_delete_many_removes_every_match(pets):
    assert pets.delete_many({"kind": "cat"}).deleted_count == 2
    assert _names(pets.find({})) == ["Rex"]


@pytest.mark.parametrize("delete", ["delete_one", "delete_many"])
def test_delete_with_no_match(pets, delete):
    assert getattr(pets, delete)({"kind": "bird"}).deleted_count == 0
    assert pets.count_documents({}) == 3
