"""Agent memory.

- SQLite memories: what each user asked the agent (saved by the agent loop).
- CandidateMemoryStore: each candidate's application status, used by the workflows.
"""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.agents.config import settings


def initialize_database():

    settings.DATABASE_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    connection = sqlite3.connect(settings.DATABASE_PATH)

    try:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                memory_type TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.commit()

    finally:

        connection.close()


def save_memory(user_id, memory_type, content):

    connection = sqlite3.connect(settings.DATABASE_PATH)

    try:

        cursor = connection.execute("""
            INSERT INTO memories (
                user_id,
                memory_type,
                content
            )
            VALUES (?, ?, ?)
        """, (user_id, memory_type, content))

        connection.commit()

        return cursor.lastrowid

    finally:

        connection.close()


def retrieve_memories(user_id, limit=5):

    connection = sqlite3.connect(settings.DATABASE_PATH)

    connection.row_factory = sqlite3.Row

    try:

        cursor = connection.execute("""
            SELECT *
            FROM memories
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (user_id, limit))

        rows = cursor.fetchall()

        return [dict(row) for row in rows]

    finally:

        connection.close()


def clear_memory(user_id):

    connection = sqlite3.connect(settings.DATABASE_PATH)

    try:

        cursor = connection.execute("""
            DELETE FROM memories
            WHERE user_id = ?
        """, (user_id,))

        connection.commit()

        return cursor.rowcount

    finally:

        connection.close()


class CandidateMemoryStore:
    """Tracks each candidate's real status and conversation history."""

    def __init__(self, storage_file: str | None = None) -> None:
        self._store: dict[str, dict] = {}
        self._storage_file = Path(storage_file) if storage_file else None
        if self._storage_file and self._storage_file.exists():
            try:
                self._store = json.loads(self._storage_file.read_text(encoding="utf-8"))
            except Exception:
                self._store = {}

    def get(self, candidate_id: str) -> dict:
        if candidate_id not in self._store:
            self._store[candidate_id] = {
                "candidate_id": candidate_id,
                "status": "applied",
                "application_id": None,
                "job_id": None,
                "job_title": None,
                "match_summary": None,
                "available_slots": [],
                "booked_slot": None,
                "messages": [],
                "updated_at": datetime.now(UTC).isoformat(),
            }
        return self._store[candidate_id]

    def update(self, candidate_id: str, **updates) -> dict:
        record = self.get(candidate_id)
        record.update(updates)
        record["updated_at"] = datetime.now(UTC).isoformat()
        self._persist()
        return record

    def add_message(self, candidate_id: str, role: str, text: str) -> None:
        record = self.get(candidate_id)
        record["messages"].append(
            {
                "role": role,
                "text": text,
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        record["messages"] = record["messages"][-30:]
        record["updated_at"] = datetime.now(UTC).isoformat()
        self._persist()

    def clear(self, candidate_id: str | None = None) -> None:
        if candidate_id is None:
            self._store.clear()
        else:
            self._store.pop(candidate_id, None)
        self._persist()

    def _persist(self) -> None:
        if not self._storage_file:
            return
        self._storage_file.parent.mkdir(parents=True, exist_ok=True)
        self._storage_file.write_text(json.dumps(self._store, indent=2), encoding="utf-8")


class SQLiteCandidateMemoryStore(CandidateMemoryStore):
    """Candidate status kept in the agent SQLite file, so it survives restarts and is shared by workers.

    Every read and write goes to SQLite (no in-process cache), so two API workers always see the
    same status for a candidate.
    """

    def __init__(self) -> None:
        super().__init__(storage_file=None)

    @staticmethod
    def _connect() -> sqlite3.Connection:
        settings.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(settings.DATABASE_PATH)
        connection.execute(
            "CREATE TABLE IF NOT EXISTS candidate_state ("
            "candidate_id TEXT PRIMARY KEY, record TEXT NOT NULL)"
        )
        return connection

    def _load(self, candidate_id: str) -> dict | None:
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT record FROM candidate_state WHERE candidate_id = ?", (candidate_id,)
            ).fetchone()
        finally:
            connection.close()
        return json.loads(row[0]) if row else None

    def _save(self, record: dict) -> None:
        connection = self._connect()
        try:
            connection.execute(
                "INSERT INTO candidate_state (candidate_id, record) VALUES (?, ?) "
                "ON CONFLICT(candidate_id) DO UPDATE SET record = excluded.record",
                (record["candidate_id"], json.dumps(record, default=str)),
            )
            connection.commit()
        finally:
            connection.close()

    def get(self, candidate_id: str) -> dict:
        record = self._load(candidate_id)
        if record is None:
            record = super().get(candidate_id)  # fresh default record
            self._store.pop(candidate_id, None)
            self._save(record)
        return record

    def update(self, candidate_id: str, **updates) -> dict:
        record = self.get(candidate_id)
        record.update(updates)
        record["updated_at"] = datetime.now(UTC).isoformat()
        self._save(record)
        return record

    def add_message(self, candidate_id: str, role: str, text: str) -> None:
        record = self.get(candidate_id)
        record["messages"].append({"role": role, "text": text, "timestamp": datetime.now(UTC).isoformat()})
        record["messages"] = record["messages"][-30:]
        record["updated_at"] = datetime.now(UTC).isoformat()
        self._save(record)

    def clear(self, candidate_id: str | None = None) -> None:
        connection = self._connect()
        try:
            if candidate_id is None:
                connection.execute("DELETE FROM candidate_state")
            else:
                connection.execute("DELETE FROM candidate_state WHERE candidate_id = ?", (candidate_id,))
            connection.commit()
        finally:
            connection.close()


# The agent's default memory is persistent; tests and scripts can pass an in-memory CandidateMemoryStore().
default_memory = SQLiteCandidateMemoryStore()
