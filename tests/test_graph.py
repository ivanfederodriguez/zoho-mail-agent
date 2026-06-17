from pathlib import Path

from zoho_mail_watcher.config import Settings
from zoho_mail_watcher.db import MessageStore
from zoho_mail_watcher.graph import run_once
from zoho_mail_watcher.models import MailMessage


class FakeSession:
    def __init__(self) -> None:
        self.page = object()
        self.closed = False

    def close(self) -> None:
        self.closed = True


def build_settings(tmp_path: Path) -> Settings:
    return Settings(
        DATABASE_PATH=str(tmp_path / "data" / "state.sqlite"),
        BROWSER_PROFILE_DIR=str(tmp_path / "browser_profile"),
        NOTIFY_TO_EMAIL="me@example.com",
        SMTP_HOST="smtp.example.com",
        SMTP_PORT=587,
        SMTP_USERNAME="bot@example.com",
        SMTP_PASSWORD="secret",
        SMTP_FROM_EMAIL="bot@example.com",
        SMTP_USE_TLS=True,
        SMTP_USE_SSL=False,
        MAX_EMAILS_TO_CHECK=20,
    )


def test_run_once_dry_run_does_not_send_or_persist(monkeypatch, tmp_path) -> None:
    settings = build_settings(tmp_path)
    sent_fingerprints: list[str] = []
    session = FakeSession()
    messages = [
        MailMessage.from_parts(
            sender="Alice",
            subject="Invoice ready",
            date="Hoy",
            snippet="Preview one",
            link="https://mail.zoho.com/1",
        ),
        MailMessage.from_parts(
            sender="Bob",
            subject="Incident update",
            date="10:31 AM",
            snippet="Preview two",
            link="https://mail.zoho.com/2",
        ),
    ]

    monkeypatch.setattr("zoho_mail_watcher.graph.ZohoBrowser.open", lambda self: session)
    monkeypatch.setattr("zoho_mail_watcher.graph.ZohoBrowser.ensure_logged_in", lambda self, page: None)
    monkeypatch.setattr("zoho_mail_watcher.graph.ZohoBrowser.scrape_inbox", lambda self, page: messages)
    monkeypatch.setattr(
        "zoho_mail_watcher.graph.SMTPNotifier.send_notification",
        lambda self, message: sent_fingerprints.append(message.fingerprint),
    )

    state = run_once(settings, dry_run=True)

    assert state["run_status"] == "success"
    assert len(state["new_messages"]) == 2
    assert state["notifications_sent"] == 0
    assert sent_fingerprints == []
    assert MessageStore(settings.database_path).count_messages() == 0
    assert session.closed is True
