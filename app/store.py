"""SQLite persistence for conversations, bindings, turns and approvals.

All durable state lives in one file under ``DATA_DIR`` (constitution Principle
VI). Calls are synchronous and short; they run on the event loop deliberately so
ordering is obvious and tests stay free of threads.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 8
TTS_MODES = ("off", "all", "auto")
# Text-only by default: a voice note is transcribed and answered in text, and
# audio is sent only when the user explicitly asks for it or enables /tts.
DEFAULT_TTS_MODE = "off"

DDL = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    chat_id           INTEGER NOT NULL,
    thread_id         INTEGER NOT NULL DEFAULT 0,
    kind              TEXT NOT NULL,
    title             TEXT,
    trigger_policy    TEXT NOT NULL DEFAULT 'mention',
    tts_mode          TEXT NOT NULL DEFAULT 'off',
    model_json        TEXT,
    agent             TEXT,
    active_session_id TEXT,
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL,
    PRIMARY KEY (chat_id, thread_id)
);

CREATE TABLE IF NOT EXISTS participants (
    user_id        INTEGER PRIMARY KEY,
    display_name   TEXT NOT NULL,
    username       TEXT,
    is_allowlisted INTEGER NOT NULL DEFAULT 0,
    first_seen     INTEGER NOT NULL,
    last_seen      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS session_bindings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    INTEGER NOT NULL,
    thread_id  INTEGER NOT NULL DEFAULT 0,
    session_id TEXT NOT NULL,
    title      TEXT,
    bound_by   INTEGER NOT NULL,
    bound_at   INTEGER NOT NULL,
    active     INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS turns (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id     INTEGER NOT NULL,
    thread_id   INTEGER NOT NULL DEFAULT 0,
    session_id  TEXT,
    user_id     INTEGER NOT NULL,
    update_id   INTEGER NOT NULL UNIQUE,
    trigger     TEXT NOT NULL,
    quote_of    INTEGER,
    status      TEXT NOT NULL,
    started_at  INTEGER,
    ended_at    INTEGER,
    cost_usd    REAL,
    tokens      INTEGER,
    error_kind  TEXT,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS pending_interactions (
    id                  TEXT PRIMARY KEY,
    kind                TEXT NOT NULL,
    session_id          TEXT NOT NULL,
    chat_id             INTEGER NOT NULL,
    thread_id           INTEGER NOT NULL DEFAULT 0,
    telegram_message_id INTEGER,
    payload_json        TEXT NOT NULL,
    state               TEXT NOT NULL DEFAULT 'pending',
    decided_by          INTEGER,
    decided_at          INTEGER,
    created_at          INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS asks (
    token        TEXT PRIMARY KEY,
    request_id   TEXT NOT NULL,
    issue        TEXT NOT NULL,
    link         TEXT NOT NULL,
    chat_id      INTEGER NOT NULL,
    thread_id    INTEGER NOT NULL DEFAULT 0,
    message_id   INTEGER,
    text         TEXT NOT NULL,
    status       TEXT NOT NULL,
    created_at   INTEGER NOT NULL,
    decided_at   INTEGER,
    decided_by   INTEGER,
    choice       TEXT,
    submitted_at INTEGER
);

CREATE INDEX IF NOT EXISTS asks_request_idx ON asks(request_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_asks_active_request
    ON asks(request_id) WHERE status NOT IN ('send_failed', 'superseded');

CREATE TABLE IF NOT EXISTS delivery (
    update_id INTEGER PRIMARY KEY,
    seen_at   INTEGER NOT NULL
);
"""


@dataclass(frozen=True, slots=True)
class Conversation:
    chat_id: int
    thread_id: int
    kind: str
    title: str | None
    trigger_policy: str
    tts_mode: str
    model_json: str | None
    agent: str | None
    active_session_id: str | None

    @property
    def model(self) -> dict[str, str] | None:
        return json.loads(self.model_json) if self.model_json else None


@dataclass(frozen=True, slots=True)
class Binding:
    session_id: str
    title: str | None
    bound_by: int
    bound_at: int
    active: bool


@dataclass(frozen=True, slots=True)
class SessionEntry:
    """One row of the /sessions listing.

    ``chat_id``/``thread_id``/``chat_title`` only carry meaning for the admin
    "all" view; the chat-scoped query fills them with the current conversation
    and no title.
    """

    session_id: str
    title: str | None
    active: bool
    turn_count: int
    last_active: int
    chat_id: int = 0
    thread_id: int = 0
    chat_title: str | None = None
    unassigned: bool = False


@dataclass(frozen=True, slots=True)
class Turn:
    id: int
    chat_id: int
    thread_id: int
    session_id: str | None
    user_id: int
    update_id: int
    trigger: str
    quote_of: int | None
    status: str
    created_at: int
    ended_at: int | None
    cost_usd: float | None
    tokens: int | None


@dataclass(frozen=True, slots=True)
class Pending:
    id: str
    kind: str
    session_id: str
    chat_id: int
    thread_id: int
    telegram_message_id: int | None
    payload: dict[str, Any]
    state: str
    decided_by: int | None


@dataclass(frozen=True, slots=True)
class Ask:
    token: str
    request_id: str
    issue: str
    link: str
    chat_id: int
    thread_id: int
    message_id: int | None
    text: str
    status: str
    decided_by: int | None
    decided_at: int | None
    choice: str | None
    submitted_at: int | None = None


class AskConflict(ValueError):
    """Raised when a request_id is reused with different card content."""


def _now() -> int:
    return int(time.time())


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        # SQLite's lower() folds ASCII only. Titles are user-authored and may be
        # Spanish, so search uses Python's casefold on both sides.
        self._conn.create_function(
            "casefold", 1, lambda value: value.casefold() if isinstance(value, str) else ""
        )

    def close(self) -> None:
        self._conn.close()

    # -- schema ---------------------------------------------------------

    def migrate(self) -> int:
        with self._conn:
            self._conn.executescript(DDL)
            row = self._conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            current = int(row["value"]) if row else 0
            if current < 2:
                columns = {
                    row["name"]
                    for row in self._conn.execute("PRAGMA table_info(conversations)").fetchall()
                }
                if "pinned_message_id" not in columns:
                    self._conn.execute(
                        "ALTER TABLE conversations ADD COLUMN pinned_message_id INTEGER"
                    )
            if current < 3:
                columns = {
                    row["name"]
                    for row in self._conn.execute("PRAGMA table_info(conversations)").fetchall()
                }
                if "tts_mode" not in columns:
                    self._conn.execute(
                        "ALTER TABLE conversations ADD COLUMN tts_mode TEXT NOT NULL DEFAULT 'off'"
                    )
            if current < 4:
                # Before v4 "off" was the implicit default, not an explicit
                # choice. Keep the historical migration, then v5 turns the
                # automatic voice replies back off.
                self._conn.execute(
                    "UPDATE conversations SET tts_mode='auto' WHERE tts_mode='off'"
                )
            if current < 5:
                # v4 defaulted to "auto" and every voice note got an unasked
                # spoken answer. Audio is now opt-in (or explicit request).
                self._conn.execute(
                    "UPDATE conversations SET tts_mode='off' WHERE tts_mode='auto'"
                )
            if current < 6:
                # bind_session used INSERT OR REPLACE without a matching unique
                # key, so every switch back to a session added a row. Collapse
                # the duplicates before the index that makes the write
                # idempotent, otherwise CREATE UNIQUE INDEX would abort on an
                # existing database. The surviving row keeps the newest title
                # and inherits "active" from any duplicate, because a switch
                # deactivated the older rows and only the newest one matters.
                self._conn.execute(
                    """
                    UPDATE session_bindings AS keep
                    SET active = 1
                    WHERE keep.id IN (
                        SELECT MAX(id) FROM session_bindings
                        GROUP BY chat_id, thread_id, session_id
                    )
                    AND EXISTS (
                        SELECT 1 FROM session_bindings x
                        WHERE x.chat_id = keep.chat_id
                          AND x.thread_id = keep.thread_id
                          AND x.session_id = keep.session_id
                          AND x.active = 1
                    )
                    """
                )
                self._conn.execute(
                    """
                    UPDATE session_bindings AS keep
                    SET title = (
                        SELECT x.title FROM session_bindings x
                        WHERE x.chat_id = keep.chat_id
                          AND x.thread_id = keep.thread_id
                          AND x.session_id = keep.session_id
                          AND x.title IS NOT NULL
                        ORDER BY x.id DESC LIMIT 1
                    )
                    WHERE keep.id IN (
                        SELECT MAX(id) FROM session_bindings
                        GROUP BY chat_id, thread_id, session_id
                    )
                    AND keep.title IS NULL
                    """
                )
                self._conn.execute(
                    "DELETE FROM session_bindings WHERE id NOT IN "
                    "(SELECT MAX(id) FROM session_bindings "
                    " GROUP BY chat_id, thread_id, session_id)"
                )
                self._conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ux_session_bindings_session "
                    "ON session_bindings(chat_id, thread_id, session_id)"
                )
            if current < 7:
                # Before 0.4.1 a new session was titled with the chat name or
                # the speaker's display name, so /sessions listed people, not
                # topics. Clear those auto-titles once; a user-set /title that
                # happens to equal a display name is the only collateral, and a
                # title can be set again.
                self._conn.execute(
                    """
                    UPDATE session_bindings
                    SET title = NULL
                    WHERE title IS NOT NULL AND (
                        title = (
                            SELECT c.title FROM conversations c
                            WHERE c.chat_id = session_bindings.chat_id
                              AND c.thread_id = session_bindings.thread_id
                        )
                        OR EXISTS (
                            SELECT 1 FROM participants p
                            WHERE p.display_name = session_bindings.title
                        )
                    )
                    """
                )
            if current < SCHEMA_VERSION:
                self._conn.execute(
                    "INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('started_at', ?)", (str(_now()),)
            )
        return SCHEMA_VERSION

    def schema_version(self) -> int:
        row = self._conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        return int(row["value"]) if row else 0

    # -- meta ------------------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return str(row["value"]) if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, value)
            )

    def bind_backend(self, backend: str) -> bool:
        """Pin which harness owns the bindings in this database.

        Returns True when the bindings were cleared because the database came
        from a different harness: a session id from one is meaningless to the
        other, and feeding it across would fail on every prompt.
        """

        previous = self.get_meta("backend")
        self.set_meta("backend", backend)
        if previous and previous != backend:
            self.clear_all_sessions()
            return True
        return False

    def clear_all_sessions(self) -> None:
        with self._conn:
            self._conn.execute("UPDATE session_bindings SET active=0")
            self._conn.execute("DELETE FROM session_bindings")
            self._conn.execute("UPDATE conversations SET active_session_id=NULL")
            self._conn.execute("DELETE FROM pending_interactions")

    # -- delivery ledger -------------------------------------------------

    def mark_seen(self, update_id: int) -> bool:
        """Return True when this update is new, False when already processed."""

        with self._conn:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO delivery(update_id, seen_at) VALUES(?, ?)",
                (update_id, _now()),
            )
        return cur.rowcount == 1

    def prune_delivery(self, keep: int = 5000) -> None:
        with self._conn:
            self._conn.execute(
                "DELETE FROM delivery WHERE update_id NOT IN "
                "(SELECT update_id FROM delivery ORDER BY update_id DESC LIMIT ?)",
                (keep,),
            )

    # -- conversations ---------------------------------------------------

    def touch_conversation(
        self, chat_id: int, thread_id: int, kind: str, title: str | None
    ) -> Conversation:
        now = _now()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO conversations(
                    chat_id, thread_id, kind, title, tts_mode, created_at, updated_at
                )
                VALUES(?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id, thread_id) DO UPDATE SET
                    title = COALESCE(excluded.title, conversations.title),
                    updated_at = excluded.updated_at
                """,
                (chat_id, thread_id, kind, title, DEFAULT_TTS_MODE, now, now),
            )
        conversation = self.get_conversation(chat_id, thread_id)
        assert conversation is not None
        return conversation

    def get_conversation(self, chat_id: int, thread_id: int = 0) -> Conversation | None:
        row = self._conn.execute(
            "SELECT * FROM conversations WHERE chat_id=? AND thread_id=?", (chat_id, thread_id)
        ).fetchone()
        return self._conversation(row)

    @staticmethod
    def _conversation(row: sqlite3.Row | None) -> Conversation | None:
        if row is None:
            return None
        return Conversation(
            chat_id=row["chat_id"],
            thread_id=row["thread_id"],
            kind=row["kind"],
            title=row["title"],
            trigger_policy=row["trigger_policy"],
            tts_mode=row["tts_mode"],
            model_json=row["model_json"],
            agent=row["agent"],
            active_session_id=row["active_session_id"],
        )

    def _set_column(self, chat_id: int, thread_id: int, column: str, value: Any) -> None:
        allowed = {"trigger_policy", "tts_mode", "model_json", "agent", "active_session_id", "title"}
        if column not in allowed:
            raise ValueError(f"column not settable: {column}")
        with self._conn:
            self._conn.execute(
                f"UPDATE conversations SET {column}=?, updated_at=? WHERE chat_id=? AND thread_id=?",
                (value, _now(), chat_id, thread_id),
            )

    def pinned_message_id(self, chat_id: int, thread_id: int) -> int | None:
        row = self._conn.execute(
            "SELECT pinned_message_id FROM conversations WHERE chat_id=? AND thread_id=?",
            (chat_id, thread_id),
        ).fetchone()
        return row["pinned_message_id"] if row and row["pinned_message_id"] else None

    def set_pinned_message_id(self, chat_id: int, thread_id: int, message_id: int) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE conversations SET pinned_message_id=?, updated_at=? "
                "WHERE chat_id=? AND thread_id=?",
                (message_id, _now(), chat_id, thread_id),
            )

    def set_trigger_policy(self, chat_id: int, thread_id: int, policy: str) -> None:
        if policy not in ("mention", "all"):
            raise ValueError("invalid trigger policy")
        self._set_column(chat_id, thread_id, "trigger_policy", policy)

    def set_tts_mode(self, chat_id: int, thread_id: int, mode: str) -> None:
        if mode not in TTS_MODES:
            raise ValueError("invalid tts mode")
        self._set_column(chat_id, thread_id, "tts_mode", mode)

    def set_model(self, chat_id: int, thread_id: int, model: dict[str, str] | None) -> None:
        self._set_column(chat_id, thread_id, "model_json", json.dumps(model) if model else None)

    def set_agent(self, chat_id: int, thread_id: int, agent: str | None) -> None:
        self._set_column(chat_id, thread_id, "agent", agent)

    # -- participants ----------------------------------------------------

    def touch_participant(
        self, user_id: int, display_name: str, username: str | None, allowlisted: bool
    ) -> None:
        now = _now()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO participants(user_id, display_name, username, is_allowlisted, first_seen, last_seen)
                VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    username = excluded.username,
                    is_allowlisted = excluded.is_allowlisted,
                    last_seen = excluded.last_seen
                """,
                (user_id, display_name, username, 1 if allowlisted else 0, now, now),
            )

    def roster(self, limit: int = 10) -> list[str]:
        rows = self._conn.execute(
            "SELECT display_name FROM participants WHERE is_allowlisted=1 "
            "ORDER BY last_seen DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [row["display_name"] for row in rows]

    def participant_name(self, user_id: int) -> str | None:
        row = self._conn.execute(
            "SELECT display_name FROM participants WHERE user_id=?", (user_id,)
        ).fetchone()
        return row["display_name"] if row else None

    # -- session bindings ------------------------------------------------

    def bind_session(
        self, chat_id: int, thread_id: int, session_id: str, title: str | None, bound_by: int
    ) -> None:
        now = _now()
        with self._conn:
            self._conn.execute(
                "UPDATE session_bindings SET active=0 WHERE chat_id=? AND thread_id=?",
                (chat_id, thread_id),
            )
            self._conn.execute(
                "INSERT INTO session_bindings"
                "(chat_id, thread_id, session_id, title, bound_by, bound_at, active) "
                "VALUES(?, ?, ?, ?, ?, ?, 1) "
                "ON CONFLICT(chat_id, thread_id, session_id) DO UPDATE SET "
                "active=1, bound_by=excluded.bound_by, bound_at=excluded.bound_at, "
                "title=COALESCE(excluded.title, session_bindings.title)",
                (chat_id, thread_id, session_id, title, bound_by, now),
            )
            self._conn.execute(
                "UPDATE conversations SET active_session_id=?, updated_at=? "
                "WHERE chat_id=? AND thread_id=?",
                (session_id, now, chat_id, thread_id),
            )

    def clear_session(self, chat_id: int, thread_id: int) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE session_bindings SET active=0 WHERE chat_id=? AND thread_id=?",
                (chat_id, thread_id),
            )
            self._conn.execute(
                "UPDATE conversations SET active_session_id=NULL, updated_at=? "
                "WHERE chat_id=? AND thread_id=?",
                (_now(), chat_id, thread_id),
            )

    def list_bindings(self, chat_id: int, thread_id: int, limit: int = 10) -> list[Binding]:
        rows = self._conn.execute(
            "SELECT session_id, title, bound_by, bound_at, active FROM session_bindings "
            "WHERE chat_id=? AND thread_id=? ORDER BY id DESC LIMIT ?",
            (chat_id, thread_id, limit),
        ).fetchall()
        return [
            Binding(
                session_id=row["session_id"],
                title=row["title"],
                bound_by=row["bound_by"],
                bound_at=row["bound_at"],
                active=bool(row["active"]),
            )
            for row in rows
        ]

    _ENTRY_COLUMNS = """
        b.chat_id AS chat_id,
        b.thread_id AS thread_id,
        b.session_id AS session_id,
        b.title AS title,
        b.active AS active,
        COALESCE(
            (SELECT MAX(t.created_at) FROM turns t WHERE t.session_id = b.session_id),
            b.bound_at
        ) AS last_active,
        (SELECT COUNT(*) FROM turns t WHERE t.session_id = b.session_id) AS turn_count
    """

    @staticmethod
    def _entry(row: sqlite3.Row) -> SessionEntry:
        keys = row.keys()
        return SessionEntry(
            session_id=row["session_id"],
            title=row["title"],
            active=bool(row["active"]),
            turn_count=int(row["turn_count"]),
            last_active=int(row["last_active"]),
            chat_id=int(row["chat_id"]),
            thread_id=int(row["thread_id"]),
            chat_title=row["chat_title"] if "chat_title" in keys else None,
        )

    def list_session_entries(
        self, chat_id: int, thread_id: int, limit: int = 10, search: str | None = None
    ) -> list[SessionEntry]:
        """This conversation's sessions, most recently active first.

        Ordering uses the last recorded turn, falling back to the moment the
        session was bound: a session that has been used recently belongs at the
        top even if the chat switched away from it long ago.
        """

        sql = (
            f"SELECT {self._ENTRY_COLUMNS} FROM session_bindings b "
            "WHERE b.chat_id=? AND b.thread_id=?"
        )
        params: list[Any] = [chat_id, thread_id]
        if search:
            sql += (
                " AND (instr(casefold(COALESCE(b.title, '')), casefold(?)) > 0"
                " OR instr(casefold(b.session_id), casefold(?)) > 0)"
            )
            params.extend([search, search])
        sql += " ORDER BY last_active DESC, b.active DESC, b.id DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [self._entry(row) for row in rows]

    def list_all_session_entries(
        self, limit: int = 50, search: str | None = None
    ) -> list[SessionEntry]:
        """Every bound session, with its origin chat title (admin view)."""

        sql = (
            f"SELECT {self._ENTRY_COLUMNS}, c.title AS chat_title "
            "FROM session_bindings b "
            "LEFT JOIN conversations c ON c.chat_id = b.chat_id AND c.thread_id = b.thread_id"
        )
        params: list[Any] = []
        if search:
            sql += (
                " WHERE (instr(casefold(COALESCE(b.title, '')), casefold(?)) > 0"
                " OR instr(casefold(b.session_id), casefold(?)) > 0)"
            )
            params.extend([search, search])
        sql += " ORDER BY last_active DESC, b.active DESC, b.id DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [self._entry(row) for row in rows]

    def get_session_entry(
        self, chat_id: int, thread_id: int, session_id: str
    ) -> SessionEntry | None:
        row = self._conn.execute(
            f"SELECT {self._ENTRY_COLUMNS} FROM session_bindings b "
            "WHERE b.chat_id=? AND b.thread_id=? AND b.session_id=?",
            (chat_id, thread_id, session_id),
        ).fetchone()
        return self._entry(row) if row else None

    def binding_title(self, chat_id: int, thread_id: int, session_id: str) -> str | None:
        row = self._conn.execute(
            "SELECT title FROM session_bindings "
            "WHERE chat_id=? AND thread_id=? AND session_id=?",
            (chat_id, thread_id, session_id),
        ).fetchone()
        return row["title"] if row else None

    def set_binding_title(
        self, chat_id: int, thread_id: int, session_id: str, title: str | None
    ) -> bool:
        with self._conn:
            cur = self._conn.execute(
                "UPDATE session_bindings SET title=? "
                "WHERE chat_id=? AND thread_id=? AND session_id=?",
                (title, chat_id, thread_id, session_id),
            )
        return cur.rowcount > 0

    def delete_session_bindings(self, session_id: str) -> int:
        """Remove every binding for a session and clear active pointers to it.

        A session can be bound to more than one conversation (the admin ``all``
        view can rebind one). Deleting it in the harness makes every binding
        stale, so all rows go and every conversation active on it points at no
        session; the next message starts a new one. Turns stay for the audit
        trail.
        """

        now = _now()
        with self._conn:
            cur = self._conn.execute(
                "DELETE FROM session_bindings WHERE session_id=?", (session_id,)
            )
            self._conn.execute(
                "UPDATE conversations SET active_session_id=NULL, updated_at=? "
                "WHERE active_session_id=?",
                (now, session_id),
            )
        return cur.rowcount

    def session_bound_elsewhere(self, session_id: str, chat_id: int, thread_id: int) -> bool:
        """True when another conversation also binds this session id."""

        row = self._conn.execute(
            "SELECT 1 FROM session_bindings "
            "WHERE session_id=? AND NOT (chat_id=? AND thread_id=?) LIMIT 1",
            (session_id, chat_id, thread_id),
        ).fetchone()
        return row is not None

    # -- turns -----------------------------------------------------------

    def record_turn(
        self,
        *,
        chat_id: int,
        thread_id: int,
        session_id: str | None,
        user_id: int,
        update_id: int,
        trigger: str,
        quote_of: int | None = None,
        status: str = "queued",
    ) -> int | None:
        """Insert a turn. Returns None when this update was already recorded."""

        try:
            with self._conn:
                cur = self._conn.execute(
                    "INSERT INTO turns(chat_id, thread_id, session_id, user_id, update_id, trigger,"
                    " quote_of, status, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        chat_id,
                        thread_id,
                        session_id,
                        user_id,
                        update_id,
                        trigger,
                        quote_of,
                        status,
                        _now(),
                    ),
                )
        except sqlite3.IntegrityError:
            return None
        return int(cur.lastrowid)

    def attach_turn_session(self, turn_id: int, session_id: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE turns SET session_id=? WHERE id=? AND session_id IS NULL",
                (session_id, turn_id),
            )

    def start_turn(self, turn_id: int) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE turns SET status='running', started_at=? WHERE id=?", (_now(), turn_id)
            )

    def finish_turn(
        self,
        turn_id: int,
        status: str,
        *,
        error_kind: str | None = None,
        cost_usd: float | None = None,
        tokens: int | None = None,
    ) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE turns SET status=?, ended_at=?, error_kind=?, cost_usd=COALESCE(?, cost_usd),"
                " tokens=COALESCE(?, tokens) WHERE id=?",
                (status, _now(), error_kind, cost_usd, tokens, turn_id),
            )

    def turns_for_session(self, session_id: str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM turns WHERE session_id=?", (session_id,)
        ).fetchone()
        return int(row["n"])

    def recent_turns(self, limit: int = 20) -> list[Turn]:
        rows = self._conn.execute(
            "SELECT * FROM turns ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            Turn(
                id=row["id"],
                chat_id=row["chat_id"],
                thread_id=row["thread_id"],
                session_id=row["session_id"],
                user_id=row["user_id"],
                update_id=row["update_id"],
                trigger=row["trigger"],
                quote_of=row["quote_of"],
                status=row["status"],
                created_at=row["created_at"],
                ended_at=row["ended_at"],
                cost_usd=row["cost_usd"],
                tokens=row["tokens"],
            )
            for row in rows
        ]

    # -- pending interactions -------------------------------------------

    def create_pending(
        self,
        *,
        pending_id: str,
        kind: str,
        session_id: str,
        chat_id: int,
        thread_id: int,
        telegram_message_id: int | None,
        payload: dict[str, Any],
    ) -> tuple[Pending | None, bool]:
        """Insert a pending interaction. Returns (existing_or_new, created)."""

        existing = self.get_pending(pending_id)
        if existing is not None and existing.state == "pending":
            return existing, False
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO pending_interactions(id, kind, session_id, chat_id, thread_id,"
                " telegram_message_id, payload_json, state, created_at)"
                " VALUES(?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
                (
                    pending_id,
                    kind,
                    session_id,
                    chat_id,
                    thread_id,
                    telegram_message_id,
                    json.dumps(payload),
                    _now(),
                ),
            )
        return self.get_pending(pending_id), True

    def set_pending_message(self, pending_id: str, message_id: int) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE pending_interactions SET telegram_message_id=? WHERE id=?",
                (message_id, pending_id),
            )

    def get_pending(self, pending_id: str) -> Pending | None:
        row = self._conn.execute(
            "SELECT * FROM pending_interactions WHERE id=?", (pending_id,)
        ).fetchone()
        if row is None:
            return None
        return Pending(
            id=row["id"],
            kind=row["kind"],
            session_id=row["session_id"],
            chat_id=row["chat_id"],
            thread_id=row["thread_id"],
            telegram_message_id=row["telegram_message_id"],
            payload=json.loads(row["payload_json"]),
            state=row["state"],
            decided_by=row["decided_by"],
        )

    def decide_pending(self, pending_id: str, user_id: int, state: str) -> tuple[bool, Pending | None]:
        """First decision wins. Returns (accepted, current)."""

        with self._conn:
            cur = self._conn.execute(
                "UPDATE pending_interactions SET state=?, decided_by=?, decided_at=? "
                "WHERE id=? AND state='pending'",
                (state, user_id, _now(), pending_id),
            )
        return cur.rowcount == 1, self.get_pending(pending_id)

    def cancel_pending_for_session(self, session_id: str) -> int:
        with self._conn:
            cur = self._conn.execute(
                "UPDATE pending_interactions SET state='cancelled', decided_at=? "
                "WHERE session_id=? AND state='pending'",
                (_now(), session_id),
            )
        return cur.rowcount

    def pending_for_session(self, session_id: str) -> list[Pending]:
        rows = self._conn.execute(
            "SELECT id FROM pending_interactions WHERE session_id=? AND state='pending'", (session_id,)
        ).fetchall()
        result: list[Pending] = []
        for row in rows:
            pending = self.get_pending(row["id"])
            if pending:
                result.append(pending)
        return result

    # -- asks (task-pick approval cards) --------------------------------

    @staticmethod
    def _ask(row: sqlite3.Row | None) -> Ask | None:
        if row is None:
            return None
        return Ask(
            token=row["token"],
            request_id=row["request_id"],
            issue=row["issue"],
            link=row["link"],
            chat_id=int(row["chat_id"]),
            thread_id=int(row["thread_id"]),
            message_id=row["message_id"],
            text=row["text"],
            status=row["status"],
            decided_by=row["decided_by"],
            decided_at=row["decided_at"],
            choice=row["choice"],
            submitted_at=row["submitted_at"],
        )

    def get_ask(self, token: str) -> Ask | None:
        row = self._conn.execute("SELECT * FROM asks WHERE token=?", (token,)).fetchone()
        return self._ask(row)

    def latest_ask_for_request(self, request_id: str) -> Ask | None:
        row = self._conn.execute(
            "SELECT * FROM asks WHERE request_id=? ORDER BY rowid DESC LIMIT 1",
            (request_id,),
        ).fetchone()
        return self._ask(row)

    def create_ask(
        self,
        *,
        token: str,
        request_id: str,
        issue: str,
        link: str,
        chat_id: int,
        thread_id: int,
        text: str,
    ) -> tuple[Ask, bool]:
        """Insert an ask unless this request already has a non-failed card.

        Returns ``(ask, created)``. A previous ``send_failed`` attempt can be
        retried with a fresh token, so a Telegram outage does not make the
        request permanently unsendable.
        """

        existing = self.latest_ask_for_request(request_id)
        if existing is not None and existing.status != "send_failed":
            return existing, False
        try:
            with self._conn:
                self._conn.execute(
                    "UPDATE asks SET status='superseded' WHERE request_id=? AND status='send_failed'",
                    (request_id,),
                )
                self._conn.execute(
                    "INSERT INTO asks(token, request_id, issue, link, chat_id, thread_id, text, status, created_at)"
                    " VALUES(?, ?, ?, ?, ?, ?, ?, 'sending', ?)",
                    (token, request_id, issue, link, chat_id, thread_id, text, _now()),
                )
        except sqlite3.IntegrityError:
            # Another caller created the active card between the read and the
            # insert; the partial unique index decided who owns this request.
            current = self.latest_ask_for_request(request_id)
            if current is not None:
                return current, False
            raise
        created = self.get_ask(token)
        assert created is not None
        return created, True

    def mark_ask_sent(self, token: str, message_id: int | None) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE asks SET message_id=?, status='open' WHERE token=? AND status='sending'",
                (message_id, token),
            )

    def mark_ask_failed(self, token: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE asks SET status='send_failed' WHERE token=? AND status='sending'",
                (token,),
            )

    def mark_ask_submitted(self, token: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE asks SET submitted_at=? WHERE token=?", (_now(), token)
            )

    def pending_ask_submissions(self) -> list[Ask]:
        """Decided asks whose attended continuation was not submitted yet."""

        rows = self._conn.execute(
            "SELECT * FROM asks WHERE status IN ('approved', 'rejected') "
            "AND submitted_at IS NULL ORDER BY rowid"
        ).fetchall()
        return [ask for row in rows if (ask := self._ask(row)) is not None]

    def claim_ask(
        self, token: str, choice: str, user_id: int, chat_id: int
    ) -> tuple[Ask | None, str | None]:
        """Atomically record the first decision for an ask.

        Returns ``(ask, None)`` on success or ``(None, reason)`` when the tap
        must be refused. ``choice`` is ``ok`` or ``no``.
        """

        status = "approved" if choice == "ok" else "rejected"
        conn = self._conn
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM asks WHERE token=?", (token,)).fetchone()
            if row is None:
                conn.rollback()
                return None, "Unknown request"
            if int(row["chat_id"]) != int(chat_id):
                conn.rollback()
                return None, "Request belongs to another chat"
            if row["status"] in ("approved", "rejected"):
                conn.rollback()
                return None, "Already resolved"
            if row["status"] != "open":
                conn.rollback()
                return None, "Request is not active"
            cur = conn.execute(
                "UPDATE asks SET status=?, choice=?, decided_at=?, decided_by=? "
                "WHERE token=? AND status='open' AND chat_id=?",
                (status, choice, _now(), user_id, token, chat_id),
            )
            if cur.rowcount != 1:
                conn.rollback()
                return None, "Already resolved"
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return self.get_ask(token), None

    # -- audit -----------------------------------------------------------

    def audit(self, limit: int = 20) -> list[dict[str, Any]]:
        turns = self.recent_turns(limit)
        names = {row["user_id"]: row["display_name"] for row in self._conn.execute(
            "SELECT user_id, display_name FROM participants"
        ).fetchall()}
        return [
            {
                "turn_id": t.id,
                "chat_id": t.chat_id,
                "thread_id": t.thread_id,
                "session_id": t.session_id,
                "user_id": t.user_id,
                "user": names.get(t.user_id, "unknown"),
                "trigger": t.trigger,
                "status": t.status,
                "created_at": t.created_at,
                "ended_at": t.ended_at,
                "cost_usd": t.cost_usd,
                "tokens": t.tokens,
            }
            for t in turns
        ]

    def counts(self) -> dict[str, int]:
        def scalar(sql: str) -> int:
            row = self._conn.execute(sql).fetchone()
            return int(row[0]) if row else 0

        return {
            "conversations": scalar("SELECT COUNT(*) FROM conversations"),
            "turns": scalar("SELECT COUNT(*) FROM turns"),
            "pending": scalar("SELECT COUNT(*) FROM pending_interactions WHERE state='pending'"),
        }

    def sessions_for_chat(self, chat_id: int) -> Iterable[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT session_id FROM session_bindings WHERE chat_id=?", (chat_id,)
        ).fetchall()
        return [row["session_id"] for row in rows]
