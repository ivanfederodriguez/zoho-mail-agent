import logging

from zoho_mail_watcher.cli import run_once_command
from zoho_mail_watcher.config import Settings


def build_settings(tmp_path) -> Settings:
    return Settings(
        DATABASE_PATH=str(tmp_path / "data" / "state.sqlite"),
        BROWSER_PROFILE_DIR=str(tmp_path / "browser_profile"),
        NOTIFY_TO_EMAIL="me@example.com",
    )


def test_run_once_login_required_non_interactive_does_not_open_browser(monkeypatch, tmp_path, caplog) -> None:
    settings = build_settings(tmp_path)
    browser_opened = {"value": False}

    monkeypatch.setattr(
        "zoho_mail_watcher.cli.run_once",
        lambda settings, mark_existing_seen=False, dry_run=False: {"run_status": "login_required"},
    )
    monkeypatch.setattr(
        "zoho_mail_watcher.cli.ZohoBrowser.setup_login",
        lambda self, wait_for_enter=True: browser_opened.__setitem__("value", True),
    )
    monkeypatch.setattr("zoho_mail_watcher.cli.sys.stdin.isatty", lambda: False)

    with caplog.at_level(logging.WARNING):
        exit_code = run_once_command(settings)

    assert exit_code == 2
    assert browser_opened["value"] is False
    assert "login_required" in caplog.text
