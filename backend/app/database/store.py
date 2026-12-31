"""SQLite persistence.

Results are write-once. Triggers in the database itself reject any attempt to change or delete
a stored run or the configuration of an experiment, so no code path can overwrite a result.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 2

_DESIGNS = """
CREATE TABLE designs (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    config TEXT NOT NULL
);
"""

#: Statements that lead from the version in the key to the next one. They only ever add; stored
#: experiments and runs stay as they are.
_MIGRATIONS = {1: _DESIGNS}

_SCHEMA = """
CREATE TABLE recordings (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    digest TEXT NOT NULL,
    description TEXT NOT NULL
);
CREATE INDEX recordings_digest ON recordings (digest);

CREATE TABLE experiments (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    status TEXT NOT NULL,
    error TEXT,
    parent_id TEXT REFERENCES experiments (id),
    config TEXT NOT NULL,
    config_digest TEXT NOT NULL,
    environment TEXT NOT NULL,
    total_runs INTEGER NOT NULL
);
CREATE TABLE experiment_recordings (
    experiment_id TEXT NOT NULL REFERENCES experiments (id),
    recording_id TEXT NOT NULL REFERENCES recordings (id),
    PRIMARY KEY (experiment_id, recording_id)
);
CREATE TABLE runs (
    experiment_id TEXT NOT NULL REFERENCES experiments (id),
    run_index INTEGER NOT NULL,
    recording_id TEXT NOT NULL,
    noise_label TEXT NOT NULL,
    seed INTEGER NOT NULL,
    method TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT NOT NULL,
    PRIMARY KEY (experiment_id, run_index)
);
CREATE TABLE project_revisions (
    revision INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    content TEXT NOT NULL
);

CREATE TRIGGER runs_no_update BEFORE UPDATE ON runs
BEGIN SELECT RAISE(ABORT, 'stored runs are immutable'); END;
CREATE TRIGGER runs_no_delete BEFORE DELETE ON runs
BEGIN SELECT RAISE(ABORT, 'stored runs are immutable'); END;
CREATE TRIGGER experiments_no_delete BEFORE DELETE ON experiments
BEGIN SELECT RAISE(ABORT, 'experiments cannot be deleted'); END;
CREATE TRIGGER experiments_fixed BEFORE UPDATE OF
    id, created_at, parent_id, config, config_digest, environment, total_runs ON experiments
BEGIN SELECT RAISE(ABORT, 'the experiment definition is immutable'); END;
"""


def now() -> str:
    """Current UTC time in ISO 8601."""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Store:
    """Thin repository over one SQLite file. A connection is opened per operation."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._write_lock = threading.Lock()
        with self._connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                self._change_schema(db, _SCHEMA + _DESIGNS, SCHEMA_VERSION)
            elif version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"{path} was written by a later version of CardioSignal (schema {version}, "
                    f"this version knows {SCHEMA_VERSION}). It was not changed."
                )
            for step in range(version, SCHEMA_VERSION) if version else ():
                self._change_schema(db, _MIGRATIONS[step], step + 1)

    @staticmethod
    def _change_schema(db: sqlite3.Connection, statements: str, version: int) -> None:
        """Apply statements and the new version number together, or neither."""
        try:
            db.executescript(f"BEGIN IMMEDIATE; {statements} PRAGMA user_version = {version}; "
                             "COMMIT;")
        except sqlite3.Error:
            if db.in_transaction:
                db.rollback()
            raise

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, timeout=30)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            with connection:
                yield connection
        finally:
            connection.close()

    def _write(self, statement: str, values: tuple[Any, ...]) -> int:
        with self._write_lock, self._connect() as db:
            return db.execute(statement, values).rowcount

    def _rows(self, query: str, values: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._connect() as db:
            return db.execute(query, values).fetchall()

    # Recordings

    def add_recording(self, recording_id: str, description: dict[str, Any]) -> None:
        self._write(
            "INSERT INTO recordings VALUES (?, ?, ?, ?, ?)",
            (recording_id, description["name"], description["created_at"], description["digest"],
             json.dumps(description, allow_nan=False)),
        )

    def recordings(self) -> list[dict[str, Any]]:
        rows = self._rows("SELECT description FROM recordings ORDER BY created_at, id")
        return [json.loads(row["description"]) for row in rows]

    def recording(self, recording_id: str) -> dict[str, Any] | None:
        rows = self._rows("SELECT description FROM recordings WHERE id = ?", (recording_id,))
        return json.loads(rows[0]["description"]) if rows else None

    def find_recordings(self, digest: str, name: str) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT description FROM recordings WHERE digest = ? AND name = ?", (digest, name)
        )
        return [json.loads(row["description"]) for row in rows]

    def recordings_with_digest(self, digest: str) -> list[dict[str, Any]]:
        rows = self._rows("SELECT description FROM recordings WHERE digest = ? "
                          "ORDER BY created_at, id", (digest,))
        return [json.loads(row["description"]) for row in rows]

    def recording_users(self, recording_id: str) -> list[str]:
        rows = self._rows(
            "SELECT experiment_id FROM experiment_recordings WHERE recording_id = ?",
            (recording_id,),
        )
        return [row["experiment_id"] for row in rows]

    def remove_recording(self, recording_id: str) -> None:
        self._write("DELETE FROM recordings WHERE id = ?", (recording_id,))

    # Experiments

    def add_experiment(self, row: dict[str, Any], recording_ids: set[str]) -> None:
        with self._write_lock, self._connect() as db:
            db.execute(
                "INSERT INTO experiments (id, name, description, created_at, status, parent_id, "
                "config, config_digest, environment, total_runs) "
                "VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?)",
                (row["id"], row["name"], row["description"], row["created_at"], row["parent_id"],
                 json.dumps(row["config"], allow_nan=False), row["config_digest"],
                 json.dumps(row["environment"]), row["total_runs"]),
            )
            db.executemany(
                "INSERT INTO experiment_recordings VALUES (?, ?)",
                [(row["id"], recording_id) for recording_id in sorted(recording_ids)],
            )

    def set_status(self, experiment_id: str, status: str, **fields: str | None) -> None:
        """Update the status and optionally ``started_at``, ``finished_at`` or ``error``."""
        assert set(fields) <= {"started_at", "finished_at", "error"}
        columns = ", ".join(["status = ?", *(f"{name} = ?" for name in fields)])
        self._write(f"UPDATE experiments SET {columns} WHERE id = ?",
                    (status, *fields.values(), experiment_id))

    def start_waiting(self, experiment_id: str) -> bool:
        """Mark a queued experiment as running. ``False`` if it is not waiting any more."""
        return self._write("UPDATE experiments SET status = 'running', started_at = ? "
                           "WHERE id = ? AND status = 'queued'", (now(), experiment_id)) == 1

    def cancel_waiting(self, experiment_id: str) -> None:
        """Mark an experiment as cancelled if it has not started."""
        self._write("UPDATE experiments SET status = 'cancelled', finished_at = ? "
                    "WHERE id = ? AND status = 'queued'", (now(), experiment_id))

    def interrupt_unfinished(self) -> None:
        """Mark experiments left over from a previous process. They are never resumed silently."""
        self._write(
            "UPDATE experiments SET status = 'interrupted', finished_at = ?, error = ? "
            "WHERE status IN ('queued', 'running')",
            (now(), "The backend stopped before this experiment finished."),
        )

    def experiments(self) -> list[dict[str, Any]]:
        rows = self._rows(_EXPERIMENT_QUERY + " GROUP BY e.id ORDER BY e.created_at DESC, e.id")
        return [_experiment(row) for row in rows]

    def experiment(self, experiment_id: str) -> dict[str, Any] | None:
        rows = self._rows(_EXPERIMENT_QUERY + " WHERE e.id = ? GROUP BY e.id", (experiment_id,))
        return _experiment(rows[0]) if rows else None

    def add_run(self, experiment_id: str, run: dict[str, Any]) -> None:
        self._write(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (experiment_id, run["index"], run["recording_id"], run["noise_label"], run["seed"],
             run["method"], run["status"], json.dumps(run, allow_nan=False)),
        )

    def runs(self, experiment_id: str) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT result FROM runs WHERE experiment_id = ? ORDER BY run_index", (experiment_id,)
        )
        return [json.loads(row["result"]) for row in rows]

    # Designs: drafts of the researcher, which unlike experiments can change

    def designs(self) -> list[dict[str, Any]]:
        rows = self._rows("SELECT * FROM designs ORDER BY updated_at DESC, id")
        return [dict(row) | {"config": json.loads(row["config"])} for row in rows]

    def design(self, design_id: str) -> dict[str, Any] | None:
        rows = self._rows("SELECT * FROM designs WHERE id = ?", (design_id,))
        return dict(rows[0]) | {"config": json.loads(rows[0]["config"])} if rows else None

    def add_design(self, row: dict[str, Any]) -> None:
        self._write("INSERT INTO designs VALUES (?, ?, ?, ?, ?)",
                    (row["id"], row["name"], row["created_at"], row["updated_at"],
                     json.dumps(row["config"], allow_nan=False)))

    def update_design(self, design_id: str, name: str, config: dict[str, Any]) -> None:
        self._write("UPDATE designs SET name = ?, config = ?, updated_at = ? WHERE id = ?",
                    (name, json.dumps(config, allow_nan=False), now(), design_id))

    def remove_design(self, design_id: str) -> None:
        self._write("DELETE FROM designs WHERE id = ?", (design_id,))

    # Project text

    def add_revision(self, content: dict[str, Any]) -> None:
        self._write("INSERT INTO project_revisions (created_at, content) VALUES (?, ?)",
                    (now(), json.dumps(content)))

    def revisions(self) -> list[dict[str, Any]]:
        rows = self._rows("SELECT * FROM project_revisions ORDER BY revision DESC")
        return [{"revision": row["revision"], "created_at": row["created_at"],
                 **json.loads(row["content"])} for row in rows]


_EXPERIMENT_QUERY = (
    "SELECT e.*, COUNT(r.run_index) AS finished_runs, "
    "COALESCE(SUM(r.status = 'failed'), 0) AS failed_runs "
    "FROM experiments e LEFT JOIN runs r ON r.experiment_id = e.id"
)


def _experiment(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["config"] = json.loads(result["config"])
    result["environment"] = json.loads(result["environment"])
    return result
