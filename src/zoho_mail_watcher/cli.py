"""Command line entrypoint."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler

from zoho_mail_watcher.config import Settings, load_settings
from zoho_mail_watcher.graph import run_once
from zoho_mail_watcher.zoho_browser import ZohoBrowser


def configure_logging(settings: Settings) -> None:
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    log_file = settings.log_dir / "zoho_mail_watcher.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )


def setup_login_command(settings: Settings) -> int:
    ZohoBrowser(settings).setup_login(wait_for_enter=True)
    return 0


def run_once_command(settings: Settings, *, mark_existing_seen: bool = False) -> int:
    state = run_once(settings, mark_existing_seen=mark_existing_seen)
    status = state.get("run_status")
    if status == "login_required":
        print("Iniciá sesión manualmente y luego volvé a ejecutar.")
        ZohoBrowser(settings).setup_login(wait_for_enter=sys.stdin.isatty())
        return 2
    if status == "baseline_required":
        print("No se enviaron avisos porque todavía no existe una línea base local.")
        print("Ejecutá: python -m zoho_mail_watcher.cli run-once --mark-existing-seen")
        return 2
    if status == "error":
        print("El run terminó con errores. Revisá logs y screenshots en ./debug/.")
        for error in state.get("errors", []):
            print(f"- {error}")
        return 1

    if mark_existing_seen:
        print(f"Correos actuales marcados como vistos: {len(state.get('raw_messages', []))}")
    else:
        print(
            "Run OK. "
            f"Detectados={len(state.get('raw_messages', []))}, "
            f"nuevos={len(state.get('new_messages', []))}, "
            f"notificados={state.get('notifications_sent', 0)}"
        )
    return 0


def daemon_command(settings: Settings) -> int:
    logger = logging.getLogger(__name__)
    scheduler = BlockingScheduler()

    def job() -> None:
        logger.info("Ejecutando revisión programada.")
        try:
            state = run_once(settings, mark_existing_seen=False)
            if state.get("run_status") == "login_required":
                logger.warning("Iniciá sesión manualmente y luego volvé a ejecutar.")
            elif state.get("run_status") == "baseline_required":
                logger.warning(
                    "No hay línea base. Ejecutá run-once --mark-existing-seen antes de dejar el daemon."
                )
            elif state.get("run_status") == "error":
                logger.error("Run con errores: %s", state.get("errors", []))
        except Exception:
            logger.exception("Falló el job programado.")

    scheduler.add_job(
        job,
        "interval",
        minutes=settings.check_interval_minutes,
        next_run_time=datetime.now(),
        id="zoho-mail-watch",
        max_instances=1,
        coalesce=True,
    )
    logger.info("Daemon iniciado. Intervalo=%s minutos", settings.check_interval_minutes)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Daemon detenido.")
    return 0


def debug_selectors_command(settings: Settings) -> int:
    messages = ZohoBrowser(settings).debug_selectors()
    print(f"Total detectado: {len(messages)}")
    return 0 if messages else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Zoho Mail local watcher")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("setup-login", help="Abre Zoho Mail visible para iniciar sesión manualmente.")

    run_once_parser = subparsers.add_parser("run-once", help="Revisa la bandeja una vez.")
    run_once_parser.add_argument(
        "--mark-existing-seen",
        action="store_true",
        help="Marca los correos detectados como vistos sin enviar notificaciones.",
    )

    subparsers.add_parser("daemon", help="Revisa la bandeja cada CHECK_INTERVAL_MINUTES.")
    subparsers.add_parser("debug-selectors", help="Abre navegador visible e imprime correos detectados.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_settings()
    configure_logging(settings)

    if args.command == "setup-login":
        return setup_login_command(settings)
    if args.command == "run-once":
        return run_once_command(settings, mark_existing_seen=args.mark_existing_seen)
    if args.command == "daemon":
        return daemon_command(settings)
    if args.command == "debug-selectors":
        return debug_selectors_command(settings)

    parser.error(f"Comando desconocido: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
