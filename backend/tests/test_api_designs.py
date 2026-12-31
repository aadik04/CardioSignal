"""Saved designs, design files and the change of the database schema."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.app.database.store import _DESIGNS, _SCHEMA, Store
from backend.app.main import create_app
from backend.app.settings import Settings

from .conftest import CONTROL, FILTER, NOISE, wait


@pytest.fixture
def design(recording):
    return {"name": "my design", "recordings": [{"recording_id": recording["id"]}],
            "noise_conditions": [NOISE], "seeds": [1, 2], "methods": [CONTROL, FILTER]}


def test_save_load_change_and_delete(client, design):
    saved = client.post("/api/designs", json=design)
    assert saved.status_code == 201
    identifier = saved.json()["id"]
    # Defaults are written out, so that a later version cannot change them.
    assert saved.json()["config"]["methods"][1]["steps"][1]["parameters"]["quality"] == 30
    assert client.post("/api/designs", json=design).status_code == 409
    changed = client.put(f"/api/designs/{identifier}", json=design | {"seeds": [5]}).json()
    assert changed["config"]["seeds"] == [5]
    copy = client.post("/api/designs", json=design | {"name": "my design (2)"}).json()
    assert client.put(f"/api/designs/{copy['id']}", json=design).status_code == 409
    assert [d["id"] for d in client.get("/api/designs").json()] == [copy["id"], identifier]
    assert client.delete(f"/api/designs/{identifier}").status_code == 204
    assert client.delete(f"/api/designs/{identifier}").status_code == 404
    assert client.put(f"/api/designs/{identifier}", json=design).status_code == 404


def test_invalid_designs_are_not_saved(client, design):
    broken = {"label": "x", "steps": [{"algorithm": "notch", "parameters": {"typo": 1}}]}
    response = client.post("/api/designs", json=design | {"methods": [broken]})
    assert response.status_code == 422
    assert "typo" in response.json()["error"]["message"]
    assert client.get("/api/designs").json() == []


def test_an_experiment_keeps_its_own_copy(client, design):
    identifier = client.post("/api/designs", json=design).json()["id"]
    experiment = client.post("/api/experiments", json=design).json()
    client.put(f"/api/designs/{identifier}", json=design | {"seeds": [9]})
    client.delete(f"/api/designs/{identifier}")
    wait(client, experiment["id"])
    assert client.get(f"/api/experiments/{experiment['id']}").json()["config"]["seeds"] == [1, 2]


def test_a_design_file_works_in_another_project(client, design, tmp_path):
    """The other project has none of the recordings. Synthetic ones are generated again."""
    identifier = client.post("/api/designs", json=design).json()["id"]
    file = json.loads(client.get(f"/api/designs/{identifier}/design.json").text)
    assert "rec_" not in json.dumps(file)
    ours = wait(client, client.post("/api/experiments", json=design).json()["id"])
    elsewhere = Settings(home=tmp_path / "other", documentation=tmp_path / "docs",
                         interface=tmp_path / "none")
    with TestClient(create_app(elsewhere), base_url="http://localhost") as other:
        config = other.post("/api/designs/read", json={"document": file}).json()
        theirs = wait(other, other.post("/api/experiments", json=config).json()["id"])
        digests = [
            [run["output_digest"] for run in place.get(f"/api/experiments/{e['id']}/runs").json()]
            for place, e in ((client, ours), (other, theirs))]
    assert digests[0] == digests[1]
    assert len(digests[0]) == 4


def test_a_design_file_names_missing_recordings(client, design):
    csv = "time,ecg\n" + "\n".join(f"{i / 100},{i % 7}" for i in range(1000))
    imported = client.post("/api/recordings/csv", files={"file": ("mine.csv", csv)},
                           data={"units": "mV", "time_unit": "s"}).json()
    design["recordings"] = [{"recording_id": imported["id"]}]
    identifier = client.post("/api/designs", json=design).json()["id"]
    file = json.loads(client.get(f"/api/designs/{identifier}/design.json").text)
    assert client.post("/api/designs/read", json={"document": file}).json()["recordings"][0][
        "recording_id"] == imported["id"]
    client.delete(f"/api/recordings/{imported['id']}")
    response = client.post("/api/designs/read", json={"document": file})
    assert response.status_code == 404
    assert "mine" in response.json()["error"]["message"]


def test_example_files_find_database_records_in_the_project(client, wfdb_files):
    document = {"recordings": {"r": {"wfdb": "mitdb/100", "dataset": "mitdb"}},
                "experiment": {"name": "x", "recordings": [{"recording_id": "r"}],
                               "methods": [CONTROL]}}
    missing = client.post("/api/designs/read", json={"document": document})
    assert missing.status_code == 404
    assert "Import it first" in missing.json()["error"]["message"]
    imported = client.post("/api/recordings/wfdb/import-path", json={
        "directory": str(wfdb_files), "record": "100", "dataset": "mitdb"}).json()
    found = client.post("/api/designs/read", json={"document": document}).json()
    assert found["recordings"][0]["recording_id"] == imported["id"]


@pytest.mark.parametrize(("change", "message"), [
    ({"format": "other"}, "not a design"),
    ({"format_version": 99}, "later version"),
    ({"recordings": []}, "must be objects"),
    ({"recordings": {"a": {}}}, "exactly one of"),
    ({"recordings": {"a": "text"}}, "exactly one of"),
    ({"recordings": {}}, "not listed"),
    ({"experiment": {"name": "x", "recordings": [], "methods": []}}, "not valid"),
    ({"recordings": {"a": {"synthetic": {"seed": 1}, "digest": "0"}}}, "makes another signal"),
])
def test_bad_design_files_are_explained(client, change, message):
    document = {"recordings": {"a": {"synthetic": {}}},
                "experiment": {"name": "x", "recordings": [{"recording_id": "a"}],
                               "methods": [CONTROL]}}
    response = client.post("/api/designs/read", json={"document": document | change})
    assert response.status_code in (409, 422)
    assert message in response.json()["error"]["message"]


# Schema


def old_database(path):
    """A project as version 0.4.0 left it."""
    db = sqlite3.connect(path)
    db.executescript(_SCHEMA + "PRAGMA user_version = 1;")
    db.execute("INSERT INTO experiments VALUES ('exp_1', 'old', '', '2026-01-01', NULL, NULL, "
               "'completed', NULL, NULL, '{}', 'd', '{}', 1)")
    db.execute("INSERT INTO runs VALUES ('exp_1', 0, 'rec', 'n', 1, 'm', 'completed', "
               "'{\"rmse\": 0.1}')")
    db.commit()
    return db


def test_a_project_of_the_previous_version_is_kept(tmp_path):
    path = tmp_path / "old.sqlite3"
    old = old_database(path)
    before = [old.execute(f"SELECT * FROM {name}").fetchall() for name in ("experiments", "runs")]
    old.close()
    store = Store(path)
    assert store.runs("exp_1") == [{"rmse": 0.1}]
    assert store.designs() == []
    db = sqlite3.connect(path)
    assert [db.execute(f"SELECT * FROM {name}").fetchall()
            for name in ("experiments", "runs")] == before
    assert db.execute("PRAGMA user_version").fetchone() == (2,)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM runs")
    db.close()
    # A migrated and a new project have the same structure.
    Store(tmp_path / "new.sqlite3")
    structure = "SELECT name, sql FROM sqlite_master ORDER BY name"
    assert (sqlite3.connect(path).execute(structure).fetchall()
            == sqlite3.connect(tmp_path / "new.sqlite3").execute(structure).fetchall())
    Store(path)  # Opening it again changes nothing.


def test_a_failed_migration_leaves_the_project_as_it_was(tmp_path):
    path = tmp_path / "old.sqlite3"
    db = old_database(path)
    db.executescript(_DESIGNS)  # The table is in the way.
    db.close()
    with pytest.raises(sqlite3.OperationalError):
        Store(path)
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA user_version").fetchone() == (1,)
    assert db.execute("SELECT COUNT(*) FROM runs").fetchone() == (1,)


def test_a_project_of_a_later_version_is_not_touched(tmp_path):
    path = tmp_path / "later.sqlite3"
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(RuntimeError, match="later version"):
        Store(path)
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone() == (99,)
