"""Best-effort parsing for Zoho inbox rows."""

from __future__ import annotations

from collections.abc import Iterable

from zoho_mail_watcher.models import MailMessage


NOISE_LINES = {
    "unread",
    "read",
    "starred",
    "not starred",
    "attachment",
    "attachments",
}

DATE_LINE_PATTERNS = (
    r"^\d{1,2}:\d{2}(?:\s?[ap]\.?m\.?)?$",
    r"^(today|tomorrow|yesterday|hoy|ayer|mañana)$",
    r"^(mon|tue|wed|thu|fri|sat|sun|lun|mar|mi[eé]|jue|vie|s[aá]b|dom)\b",
    r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|ene|abr|ago|dic)\b",
    r"^\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?$",
)


def normalize_text(value: str | None) -> str:
    return " ".join((value or "").split())


def looks_like_date_line(value: str) -> bool:
    import re

    cleaned = normalize_text(value).lower()
    return any(re.match(pattern, cleaned, re.IGNORECASE) for pattern in DATE_LINE_PATTERNS)


def split_candidate_lines(text: str) -> list[str]:
    lines = [normalize_text(line) for line in text.splitlines()]
    cleaned: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if not line:
            continue
        if line.lower() in NOISE_LINES:
            continue
        if line in seen:
            continue
        cleaned.append(line)
        seen.add(line)
    return cleaned


def parse_message_candidate(text: str, *, link: str = "") -> MailMessage | None:
    """Parse a visible row-like text block into a message summary.

    Zoho's web UI is client-rendered and can change class names. This parser keeps
    assumptions minimal: sender first, subject second, date usually last, and the
    middle lines as snippet.
    """
    lines = split_candidate_lines(text)
    if len(lines) < 2:
        return None

    sender = lines[0]
    subject = lines[1]
    date = ""
    snippet = ""

    if len(lines) == 3:
        if looks_like_date_line(lines[2]):
            date = lines[2]
        else:
            snippet = lines[2]
    elif len(lines) >= 4:
        if looks_like_date_line(lines[-1]):
            date = lines[-1]
            snippet = " ".join(lines[2:-1])
        else:
            snippet = " ".join(lines[2:])

    return MailMessage.from_parts(
        sender=sender,
        subject=subject,
        date=date,
        snippet=snippet,
        link=link,
    )


def parse_message_candidates(candidates: Iterable[tuple[str, str]]) -> list[MailMessage]:
    messages: list[MailMessage] = []
    seen: set[str] = set()
    for text, link in candidates:
        message = parse_message_candidate(text, link=link)
        if message is None or message.fingerprint in seen:
            continue
        messages.append(message)
        seen.add(message.fingerprint)
    return messages
