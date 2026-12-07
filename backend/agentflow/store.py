from __future__ import annotations

import sqlite3
from pathlib import Path

from .models import Event, Run, now


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def create(self, run: Run):
        with self.connect() as db:
            db.execute("INSERT INTO runs VALUES (?, ?)", (run.id, run.model_dump_json()))
        return run

    def get(self, run_id: str) -> Run:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return Run.model_validate_json(row[0])

    def list(self):
        with self.connect() as db:
            rows = db.execute("SELECT payload FROM runs ORDER BY rowid DESC").fetchall()
        return [Run.model_validate_json(row[0]) for row in rows]

    def mutate(self, run_id, change, expected=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            run = Run.model_validate_json(row[0])
            if expected is not None and run.revision != expected:
                raise Conflict("This run changed. Refresh before submitting your decision.")
            change(run)
            run.revision += 1
            run.updated_at = now()
            db.execute("UPDATE runs SET payload=? WHERE id=?", (run.model_dump_json(), run_id))
        return run

    def recover(self):
        # Never replay external writes or an interrupted CLI invocation automatically.
        for item in self.list():
            if item.status == "busy":

                def mark(run):
                    run.status = "interrupted"
                    run.error = (
                        "Server restarted during work. Inspect the workspace and logs before resuming."
                    )
                    run.events.append(Event(kind="interrupted", message=run.error))

                self.mutate(item.id, mark)
