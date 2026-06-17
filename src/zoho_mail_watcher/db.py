"""SQLite persistence for already processed messages."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from zoho_mail_watcher.models import MailMessage


SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_messages (
    fingerprint TEXT PRIMARY KEY,
    sender TEXT NOT NULL,
    subject TEXT NOT NULL,
    message_date TEXT NOT NULL,
    snippet TEXT NOT NULL,
    link TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    notified_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_seen_messages_first_seen_at
ON seen_messages(first_seen_at);
"""


class MessageStore:
    """Small SQLite repository for message state."""

    def __init__(self, database_path: Path | str) -> None:
        self.database_path = Path(database_path)

    def connect(self) -> sqlite3.Connection:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL;")
        connection.execute("PRAGMA foreign_keys=ON;")
        return connection

    def initialize(self) -> None:
        with closing(self.connect()) as connection:
            with connection:
                connection.executescript(SCHEMA)

    def load_seen_fingerprints(self) -> set[str]:
        self.initialize()
        with closing(self.connect()) as connection:
            rows = connection.execute("SELECT fingerprint FROM seen_messages").fetchall()
        return {row["fingerprint"] for row in rows}

    def save_messages(self, messages: Iterable[MailMessage], *, notified: bool) -> int:
        self.initialize()
        now = datetime.now(timezone.utc).isoformat()
        notified_at = now if notified else None
        inserted = 0

        with closing(self.connect()) as connection:
            with connection:
                for message in messages:
                    cursor = connection.execute(
                        """
                        INSERT OR IGNORE INTO seen_messages (
                            fingerprint,
                            sender,
                            subject,
                            message_date,
                            snippet,
                            link,
                            first_seen_at,
                            notified_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            message.fingerprint,
                            message.sender,
                            message.subject,
                            message.date,
                            message.snippet,
                            message.link,
                            now,
                            notified_at,
                        ),
                    )
                    inserted += cursor.rowcount

                    if notified:
                        connection.execute(
                            """
                            UPDATE seen_messages
                            SET notified_at = COALESCE(notified_at, ?)
                            WHERE fingerprint = ?
                            """,
                            (now, message.fingerprint),
                        )

        return inserted

    def count_messages(self) -> int:
        self.initialize()
        with closing(self.connect()) as connection:
            row = connection.execute("SELECT COUNT(*) AS total FROM seen_messages").fetchone()
        return int(row["total"])

    def get_message(self, fingerprint: str) -> MailMessage | None:
        self.initialize()
        with closing(self.connect()) as connection:
            row = connection.execute(
                """
                SELECT fingerprint, sender, subject, message_date, snippet, link
                FROM seen_messages
                WHERE fingerprint = ?
                """,
                (fingerprint,),
            ).fetchone()
        if row is None:
            return None
        return MailMessage(
            fingerprint=row["fingerprint"],
            sender=row["sender"],
            subject=row["subject"],
            date=row["message_date"],
            snippet=row["snippet"],
            link=row["link"],
        )
