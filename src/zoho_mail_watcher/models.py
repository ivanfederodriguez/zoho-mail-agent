"""Domain models for mailbox messages."""

from __future__ import annotations

from hashlib import sha256

from pydantic import BaseModel, Field, model_validator


def _clean(value: str | None) -> str:
    return " ".join((value or "").split())


def message_fingerprint(sender: str, subject: str, date: str, snippet: str) -> str:
    """Build the stable fingerprint requested for de-duplication."""
    raw = f"{_clean(sender)}{_clean(subject)}{_clean(date)}{_clean(snippet)}"
    return sha256(raw.encode("utf-8")).hexdigest()


class MailMessage(BaseModel):
    """A lightweight inbox row captured from Zoho Mail."""

    sender: str
    subject: str = ""
    date: str = ""
    snippet: str = ""
    link: str = ""
    fingerprint: str = Field(default="")

    @model_validator(mode="after")
    def ensure_fingerprint(self) -> "MailMessage":
        if not self.fingerprint:
            self.fingerprint = message_fingerprint(
                self.sender,
                self.subject,
                self.date,
                self.snippet,
            )
        return self

    @classmethod
    def from_parts(
        cls,
        *,
        sender: str,
        subject: str,
        date: str = "",
        snippet: str = "",
        link: str = "",
    ) -> "MailMessage":
        return cls(
            sender=_clean(sender),
            subject=_clean(subject),
            date=_clean(date),
            snippet=_clean(snippet),
            link=link.strip(),
        )
