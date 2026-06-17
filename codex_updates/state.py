from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sqlite3


@dataclass(frozen=True)
class Draft:
    identifier: int
    kind: str
    text: str
    status: str
    release_identifier: str
    tag_name: str
    title: str
    source_url: str
    created_at: str
    published_at: str


@dataclass(frozen=True)
class PostEvent:
    identifier: int
    event_type: str
    release_identifier: str
    tag_name: str
    destination: str
    detail: str
    created_at: str


class StateStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self):
        return sqlite3.connect(self.path)

    def _ensure_schema(self) -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS seen_releases (
                    identifier TEXT PRIMARY KEY,
                    tag_name TEXT NOT NULL,
                    seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    release_identifier TEXT NOT NULL DEFAULT '',
                    tag_name TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    source_url TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    published_at TEXT NOT NULL DEFAULT ''
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS post_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    release_identifier TEXT NOT NULL DEFAULT '',
                    tag_name TEXT NOT NULL DEFAULT '',
                    destination TEXT NOT NULL DEFAULT '',
                    detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.commit()
        finally:
            connection.close()

    def is_seen(self, identifier: str) -> bool:
        connection = self._connect()
        try:
            cursor = connection.execute(
                "SELECT 1 FROM seen_releases WHERE identifier = ? LIMIT 1",
                (identifier,),
            )
            return cursor.fetchone() is not None
        finally:
            connection.close()

    def mark_seen(self, identifier: str, tag_name: str) -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT OR REPLACE INTO seen_releases (identifier, tag_name, seen_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                """,
                (identifier, tag_name),
            )
            connection.commit()
        finally:
            connection.close()

    def is_initialized(self) -> bool:
        connection = self._connect()
        try:
            cursor = connection.execute(
                "SELECT value FROM metadata WHERE key = 'initialized' LIMIT 1"
            )
            row = cursor.fetchone()
            return bool(row and row[0] == "1")
        finally:
            connection.close()

    def mark_initialized(self) -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT OR REPLACE INTO metadata (key, value)
                VALUES ('initialized', '1')
                """
            )
            connection.commit()
        finally:
            connection.close()

    def create_draft(
        self,
        *,
        kind: str,
        text: str,
        release_identifier: str = "",
        tag_name: str = "",
        title: str = "",
        source_url: str = "",
    ) -> int:
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                INSERT INTO drafts (kind, text, release_identifier, tag_name, title, source_url)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (kind, text, release_identifier, tag_name, title, source_url),
            )
            connection.commit()
            return int(cursor.lastrowid)
        finally:
            connection.close()

    def get_draft(self, draft_id: int) -> Draft | None:
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                SELECT id, kind, text, status, release_identifier, tag_name, title, source_url, created_at, published_at
                FROM drafts
                WHERE id = ?
                LIMIT 1
                """,
                (draft_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return _draft_from_row(row)
        finally:
            connection.close()

    def list_drafts(self, limit: int = 10, status: str = "") -> tuple[Draft, ...]:
        connection = self._connect()
        try:
            if status:
                cursor = connection.execute(
                    """
                    SELECT id, kind, text, status, release_identifier, tag_name, title, source_url, created_at, published_at
                    FROM drafts
                    WHERE status = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (status, limit),
                )
            else:
                cursor = connection.execute(
                    """
                    SELECT id, kind, text, status, release_identifier, tag_name, title, source_url, created_at, published_at
                    FROM drafts
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                )
            return tuple(_draft_from_row(row) for row in cursor.fetchall())
        finally:
            connection.close()

    def mark_draft_published(self, draft_id: int) -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                UPDATE drafts
                SET status = 'published', published_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (draft_id,),
            )
            connection.commit()
        finally:
            connection.close()

    def mark_draft_failed(self, draft_id: int) -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                UPDATE drafts
                SET status = 'failed'
                WHERE id = ?
                """,
                (draft_id,),
            )
            connection.commit()
        finally:
            connection.close()

    def record_event(
        self,
        *,
        event_type: str,
        release_identifier: str = "",
        tag_name: str = "",
        destination: str = "",
        detail: str = "",
    ) -> int:
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                INSERT INTO post_events (event_type, release_identifier, tag_name, destination, detail)
                VALUES (?, ?, ?, ?, ?)
                """,
                (event_type, release_identifier, tag_name, destination, detail),
            )
            connection.commit()
            return int(cursor.lastrowid)
        finally:
            connection.close()

    def recent_events(self, limit: int = 10) -> tuple[PostEvent, ...]:
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                SELECT id, event_type, release_identifier, tag_name, destination, detail, created_at
                FROM post_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )
            return tuple(_event_from_row(row) for row in cursor.fetchall())
        finally:
            connection.close()


def _draft_from_row(row) -> Draft:
    return Draft(
        identifier=int(row[0]),
        kind=str(row[1]),
        text=str(row[2]),
        status=str(row[3]),
        release_identifier=str(row[4]),
        tag_name=str(row[5]),
        title=str(row[6]),
        source_url=str(row[7]),
        created_at=str(row[8]),
        published_at=str(row[9]),
    )


def _event_from_row(row) -> PostEvent:
    return PostEvent(
        identifier=int(row[0]),
        event_type=str(row[1]),
        release_identifier=str(row[2]),
        tag_name=str(row[3]),
        destination=str(row[4]),
        detail=str(row[5]),
        created_at=str(row[6]),
    )
