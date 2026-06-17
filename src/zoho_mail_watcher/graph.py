"""LangGraph workflow for one inbox check."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from zoho_mail_watcher.config import Settings
from zoho_mail_watcher.db import MessageStore
from zoho_mail_watcher.models import MailMessage
from zoho_mail_watcher.notifier import SMTPNotifier
from zoho_mail_watcher.zoho_browser import BrowserSession, LoginRequiredError, ScrapeError, ZohoBrowser

logger = logging.getLogger(__name__)


class WatcherState(TypedDict, total=False):
    started_at: str
    raw_messages: list[MailMessage]
    new_messages: list[MailMessage]
    notifications_sent: int
    errors: list[str]
    run_status: str
    seen_fingerprints: set[str]
    mark_existing_seen: bool
    dry_run: bool
    notified_messages: list[MailMessage]
    browser_session: BrowserSession


def build_graph(settings: Settings):
    store = MessageStore(settings.database_path)
    browser = ZohoBrowser(settings)
    notifier = SMTPNotifier(settings)

    def load_state(state: WatcherState) -> dict[str, Any]:
        logger.info("Cargando estado desde SQLite: %s", settings.database_path)
        return {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "raw_messages": [],
            "new_messages": [],
            "notifications_sent": 0,
            "errors": [],
            "run_status": "running",
            "seen_fingerprints": store.load_seen_fingerprints(),
            "notified_messages": [],
            "mark_existing_seen": bool(state.get("mark_existing_seen", False)),
            "dry_run": bool(state.get("dry_run", False)),
        }

    def open_zoho(state: WatcherState) -> dict[str, Any]:
        if state.get("run_status") != "running":
            return {}
        logger.info("Abriendo navegador persistente de Zoho.")
        try:
            return {"browser_session": browser.open()}
        except Exception as exc:
            logger.exception("No se pudo abrir Zoho Mail.")
            return {"run_status": "error", "errors": _append_error(state, str(exc))}

    def ensure_logged_in(state: WatcherState) -> dict[str, Any]:
        if state.get("run_status") != "running":
            return {}
        session = state.get("browser_session")
        if session is None:
            return {"run_status": "error", "errors": _append_error(state, "No hay sesión de navegador abierta.")}
        try:
            browser.ensure_logged_in(session.page)
            logger.info("Sesión de Zoho activa.")
            return {}
        except LoginRequiredError as exc:
            logger.warning(str(exc))
            return {"run_status": "login_required", "errors": _append_error(state, str(exc))}

    def scrape_inbox(state: WatcherState) -> dict[str, Any]:
        if state.get("run_status") != "running":
            return {}
        session = state.get("browser_session")
        if session is None:
            return {"run_status": "error", "errors": _append_error(state, "No hay sesión de navegador abierta.")}
        try:
            messages = browser.scrape_inbox(session.page)
            return {"raw_messages": messages}
        except LoginRequiredError as exc:
            return {"run_status": "login_required", "errors": _append_error(state, str(exc))}
        except ScrapeError as exc:
            return {"run_status": "error", "errors": _append_error(state, str(exc))}

    def filter_new_messages(state: WatcherState) -> dict[str, Any]:
        if state.get("run_status") != "running":
            return {}
        if state.get("mark_existing_seen", False):
            logger.info("Modo mark-existing-seen activo: no se enviarán notificaciones.")
            return {"new_messages": []}
        seen = state.get("seen_fingerprints", set())
        raw_messages = state.get("raw_messages", [])
        if not seen and raw_messages and not state.get("dry_run", False):
            message = (
                "La base SQLite todavía no tiene línea base. "
                "Ejecutá primero: python -m zoho_mail_watcher.cli run-once --mark-existing-seen"
            )
            logger.warning(message)
            return {"new_messages": [], "run_status": "baseline_required", "errors": _append_error(state, message)}
        new_messages = [message for message in raw_messages if message.fingerprint not in seen]
        logger.info("Correos nuevos detectados: %s", len(new_messages))
        return {"new_messages": new_messages}

    def send_notifications(state: WatcherState) -> dict[str, Any]:
        if state.get("run_status") != "running":
            return {}
        if state.get("mark_existing_seen", False):
            return {"notifications_sent": 0, "notified_messages": []}
        if state.get("dry_run", False):
            logger.info("Modo dry-run activo: no se enviarán notificaciones SMTP.")
            return {"notifications_sent": 0, "notified_messages": []}

        notified_messages: list[MailMessage] = []
        errors = list(state.get("errors", []))
        for message in state.get("new_messages", []):
            try:
                notifier.send_notification(message)
                notified_messages.append(message)
            except Exception as exc:
                logger.exception("No se pudo enviar notificación para %s", message.fingerprint)
                errors.append(f"SMTP: {exc}")

        status = "running" if not errors else "error"
        return {
            "notifications_sent": len(notified_messages),
            "notified_messages": notified_messages,
            "errors": errors,
            "run_status": status,
        }

    def persist_seen_messages(state: WatcherState) -> dict[str, Any]:
        if state.get("run_status") in {"login_required", "baseline_required"}:
            return {}
        if state.get("dry_run", False):
            logger.info("Modo dry-run activo: no se persistirán correos vistos.")
            return {}
        if state.get("mark_existing_seen", False):
            messages = state.get("raw_messages", [])
            inserted = store.save_messages(messages, notified=False)
            logger.info("Correos actuales marcados como vistos: %s", inserted)
            return {}

        notified_messages = state.get("notified_messages", [])
        if notified_messages:
            inserted = store.save_messages(notified_messages, notified=True)
            logger.info("Correos notificados guardados como vistos: %s", inserted)
        return {}

    def finish(state: WatcherState) -> dict[str, Any]:
        session = state.get("browser_session")
        if session is not None:
            session.close()
        status = state.get("run_status", "running")
        if status == "running":
            status = "success"
        logger.info(
            "Run finalizado status=%s raw=%s new=%s sent=%s errors=%s",
            status,
            len(state.get("raw_messages", [])),
            len(state.get("new_messages", [])),
            state.get("notifications_sent", 0),
            len(state.get("errors", [])),
        )
        return {"run_status": status}

    workflow = StateGraph(WatcherState)
    workflow.add_node("load_state", load_state)
    workflow.add_node("open_zoho", open_zoho)
    workflow.add_node("ensure_logged_in", ensure_logged_in)
    workflow.add_node("scrape_inbox", scrape_inbox)
    workflow.add_node("filter_new_messages", filter_new_messages)
    workflow.add_node("send_notifications", send_notifications)
    workflow.add_node("persist_seen_messages", persist_seen_messages)
    workflow.add_node("finish", finish)

    workflow.set_entry_point("load_state")
    workflow.add_edge("load_state", "open_zoho")
    workflow.add_edge("open_zoho", "ensure_logged_in")
    workflow.add_edge("ensure_logged_in", "scrape_inbox")
    workflow.add_edge("scrape_inbox", "filter_new_messages")
    workflow.add_edge("filter_new_messages", "send_notifications")
    workflow.add_edge("send_notifications", "persist_seen_messages")
    workflow.add_edge("persist_seen_messages", "finish")
    workflow.add_edge("finish", END)
    return workflow.compile()


def run_once(settings: Settings, *, mark_existing_seen: bool = False, dry_run: bool = False) -> WatcherState:
    graph = build_graph(settings)
    return graph.invoke({"mark_existing_seen": mark_existing_seen, "dry_run": dry_run})


def _append_error(state: WatcherState, message: str) -> list[str]:
    return [*state.get("errors", []), message]
