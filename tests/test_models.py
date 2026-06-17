from hashlib import sha256

from zoho_mail_watcher.models import MailMessage, message_fingerprint


def test_message_fingerprint_matches_required_sha256_concat() -> None:
    expected = sha256("AliceSubjectTodayPreview".encode("utf-8")).hexdigest()

    assert message_fingerprint("Alice", "Subject", "Today", "Preview") == expected


def test_mail_message_generates_stable_fingerprint() -> None:
    first = MailMessage.from_parts(
        sender=" Alice ",
        subject=" Subject ",
        date=" Today ",
        snippet=" Preview ",
        link="https://mail.zoho.com/",
    )
    second = MailMessage.from_parts(
        sender="Alice",
        subject="Subject",
        date="Today",
        snippet="Preview",
        link="https://mail.zoho.com/",
    )

    assert first.fingerprint == second.fingerprint
