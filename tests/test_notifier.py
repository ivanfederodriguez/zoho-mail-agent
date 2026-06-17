from email.message import EmailMessage as MimeEmailMessage

from zoho_mail_watcher.config import Settings
from zoho_mail_watcher.models import MailMessage
from zoho_mail_watcher.notifier import SMTPNotifier


class FakeSMTP:
    sent_messages: list[MimeEmailMessage] = []
    login_calls: list[tuple[str, str]] = []
    starttls_called = False

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *args) -> None:
        return None

    def ehlo(self) -> None:
        return None

    def starttls(self, context) -> None:
        FakeSMTP.starttls_called = True

    def login(self, username: str, password: str) -> None:
        FakeSMTP.login_calls.append((username, password))

    def send_message(self, message: MimeEmailMessage) -> None:
        FakeSMTP.sent_messages.append(message)


class FakeSMTPSSL(FakeSMTP):
    ssl_used = False

    def __init__(self, host: str, port: int, timeout: int, context=None) -> None:
        super().__init__(host, port, timeout)
        FakeSMTPSSL.ssl_used = True


def test_smtp_notifier_sends_summary_only(monkeypatch) -> None:
    FakeSMTP.sent_messages = []
    FakeSMTP.login_calls = []
    FakeSMTP.starttls_called = False
    FakeSMTPSSL.ssl_used = False
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    settings = Settings(
        SMTP_HOST="smtp.example.com",
        SMTP_PORT=587,
        SMTP_USERNAME="bot@example.com",
        SMTP_PASSWORD="secret",
        SMTP_FROM_EMAIL="bot@example.com",
        NOTIFY_TO_EMAIL="me@example.com",
        SMTP_USE_TLS=True,
    )
    message = MailMessage.from_parts(
        sender="Alice",
        subject="Important",
        date="Today",
        snippet="Short preview only",
        link="https://mail.zoho.com/",
    )

    SMTPNotifier(settings).send_notification(message)

    assert FakeSMTP.starttls_called is True
    assert FakeSMTP.login_calls == [("bot@example.com", "secret")]
    assert len(FakeSMTP.sent_messages) == 1
    sent = FakeSMTP.sent_messages[0]
    assert sent["To"] == "me@example.com"
    assert sent["Subject"] == "Nuevo correo en Zoho: Important"
    assert "Short preview only" in sent.get_content()
    assert "contenido completo" in sent.get_content()
    assert settings.smtp_transport == "starttls"
    assert FakeSMTPSSL.ssl_used is False


def test_smtp_notifier_supports_implicit_ssl(monkeypatch) -> None:
    FakeSMTP.sent_messages = []
    FakeSMTP.login_calls = []
    FakeSMTP.starttls_called = False
    FakeSMTPSSL.ssl_used = False
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    monkeypatch.setattr("smtplib.SMTP_SSL", FakeSMTPSSL)
    settings = Settings(
        SMTP_HOST="smtp.example.com",
        SMTP_PORT=465,
        SMTP_USERNAME="bot@example.com",
        SMTP_PASSWORD="secret",
        SMTP_FROM_EMAIL="bot@example.com",
        NOTIFY_TO_EMAIL="me@example.com",
        SMTP_USE_TLS=False,
        SMTP_USE_SSL=True,
    )
    message = MailMessage.from_parts(
        sender="Alice",
        subject="Secure",
        date="Today",
        snippet="SSL preview",
        link="https://mail.zoho.com/",
    )

    SMTPNotifier(settings).send_notification(message)

    assert FakeSMTPSSL.ssl_used is True
    assert FakeSMTP.starttls_called is False
    assert FakeSMTP.login_calls == [("bot@example.com", "secret")]
    assert len(FakeSMTP.sent_messages) == 1
    assert settings.smtp_transport == "ssl"
