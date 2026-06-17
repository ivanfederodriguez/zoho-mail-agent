"""SMTP notification delivery."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage as MimeEmailMessage

from zoho_mail_watcher.config import Settings
from zoho_mail_watcher.models import MailMessage

logger = logging.getLogger(__name__)


class NotificationConfigError(RuntimeError):
    """Raised when SMTP settings are incomplete."""


class SMTPNotifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def validate(self) -> None:
        missing = []
        if not self.settings.smtp_host:
            missing.append("SMTP_HOST")
        if not self.settings.notify_to_email:
            missing.append("NOTIFY_TO_EMAIL")
        if not self.settings.smtp_sender:
            missing.append("SMTP_FROM_EMAIL or SMTP_USERNAME")
        if missing:
            raise NotificationConfigError(
                "SMTP incompleto. Configurá: " + ", ".join(missing)
            )

    def build_message(self, message: MailMessage) -> MimeEmailMessage:
        self.validate()
        subject = message.subject or "(sin asunto)"
        mail = MimeEmailMessage()
        mail["From"] = self.settings.smtp_sender
        mail["To"] = self.settings.notify_to_email
        mail["Subject"] = f"Nuevo correo en Zoho: {subject}"
        mail.set_content(
            "\n".join(
                [
                    "Apareció un correo nuevo en Zoho Mail.",
                    "",
                    f"Remitente: {message.sender}",
                    f"Asunto: {subject}",
                    f"Fecha: {message.date or '(no detectada)'}",
                    f"Snippet: {message.snippet or '(sin vista previa)'}",
                    f"Link: {message.link or self.settings.zoho_inbox_url}",
                    "",
                    "Nota: este aviso no incluye el contenido completo del correo.",
                ]
            )
        )
        return mail

    def send_notification(self, message: MailMessage) -> None:
        mail = self.build_message(message)
        logger.info(
            "Enviando notificación SMTP para fingerprint=%s transporte=%s",
            message.fingerprint,
            self.settings.smtp_transport,
        )

        if self.settings.smtp_use_ssl:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(
                self.settings.smtp_host,
                self.settings.smtp_port,
                timeout=30,
                context=context,
            ) as server:
                self._login_if_needed(server)
                server.send_message(mail)
        elif self.settings.smtp_use_tls:
            context = ssl.create_default_context()
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=30) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                self._login_if_needed(server)
                server.send_message(mail)
        else:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=30) as server:
                self._login_if_needed(server)
                server.send_message(mail)

    def _login_if_needed(self, server: smtplib.SMTP) -> None:
        if self.settings.smtp_username and self.settings.smtp_password_value:
            server.login(self.settings.smtp_username, self.settings.smtp_password_value)
