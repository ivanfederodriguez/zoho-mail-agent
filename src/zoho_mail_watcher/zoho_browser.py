"""Playwright browser automation for Zoho Mail."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from playwright.sync_api import BrowserContext, Locator, Page, Playwright, TimeoutError, sync_playwright

from zoho_mail_watcher.config import Settings
from zoho_mail_watcher.models import MailMessage
from zoho_mail_watcher.parser import parse_message_candidates

logger = logging.getLogger(__name__)


class LoginRequiredError(RuntimeError):
    """Zoho redirected to a login or verification screen."""


class ScrapeError(RuntimeError):
    """Inbox scraping failed."""


@dataclass
class BrowserSession:
    playwright: Playwright
    context: BrowserContext
    page: Page

    def close(self) -> None:
        try:
            self.context.close()
        finally:
            self.playwright.stop()


class ZohoBrowser:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def open(self, *, force_visible: bool = False) -> BrowserSession:
        self.settings.ensure_directories()
        playwright = sync_playwright().start()
        headless = False if force_visible else self.settings.headless
        launch_options: dict[str, Any] = {
            "user_data_dir": str(self.settings.browser_profile_dir),
            "headless": headless,
            "viewport": {"width": 1440, "height": 1000},
            "locale": "es-AR",
            "timezone_id": "America/Argentina/Cordoba",
        }
        if headless:
            # Zoho rejects Playwright's legacy headless shell and its HeadlessChrome UA.
            # The full Chromium channel keeps behavior aligned with the visible login session.
            launch_options.update(
                channel="chromium",
                args=["--disable-blink-features=AutomationControlled"],
                user_agent=self._headless_user_agent(playwright),
            )
        context = playwright.chromium.launch_persistent_context(**launch_options)
        page = context.pages[0] if context.pages else context.new_page()
        logger.info("Abriendo Zoho Mail: %s", self.settings.zoho_inbox_url)
        page.goto(self.settings.zoho_inbox_url, wait_until="domcontentloaded", timeout=60_000)
        return BrowserSession(playwright=playwright, context=context, page=page)

    @staticmethod
    def _headless_user_agent(playwright: Playwright) -> str:
        browser = playwright.chromium.launch(headless=True, channel="chromium")
        try:
            page = browser.new_page()
            user_agent = page.evaluate("navigator.userAgent")
            return str(user_agent).replace("HeadlessChrome/", "Chrome/")
        finally:
            browser.close()

    def setup_login(self, *, wait_for_enter: bool = True) -> None:
        session = self.open(force_visible=True)
        try:
            message = (
                "Iniciá sesión manualmente y luego volvé a ejecutar. "
                "No se guardará tu contraseña de Zoho; Playwright persistirá cookies/sesión en "
                f"{self.settings.browser_profile_dir}."
            )
            logger.warning(message)
            print(message)
            if wait_for_enter:
                input("Cuando termines de iniciar sesión en la ventana del navegador, presioná Enter para cerrar... ")
        finally:
            session.close()

    def ensure_logged_in(self, page: Page) -> None:
        try:
            page.wait_for_load_state("domcontentloaded", timeout=20_000)
            page.wait_for_timeout(2_000)
        except TimeoutError:
            logger.warning("Timeout esperando carga inicial; se intentará detectar sesión de todos modos.")

        current_url = page.url.lower()
        if "accounts.zoho" in current_url or "signin" in current_url or "login" in current_url:
            raise LoginRequiredError("Iniciá sesión manualmente y luego volvé a ejecutar.")

        login_patterns = re.compile(
            r"(sign in|iniciar sesi[oó]n|email address|correo electr[oó]nico|password|contrase[nñ]a|verification|2fa)",
            re.IGNORECASE,
        )
        try:
            if page.get_by_text(login_patterns).count() > 0 and not self._has_mail_shell(page):
                raise LoginRequiredError("Iniciá sesión manualmente y luego volvé a ejecutar.")
        except TimeoutError:
            logger.debug("No se pudo evaluar texto de login por timeout.")

    def scrape_inbox(self, page: Page) -> list[MailMessage]:
        try:
            page.wait_for_load_state("domcontentloaded", timeout=20_000)
            page.wait_for_timeout(4_000)
            self.ensure_logged_in(page)
            candidates = self._collect_candidate_rows(page)
            messages = parse_message_candidates(candidates)
            if not messages:
                screenshot, dump_path = self.save_debug_artifacts(
                    page,
                    candidates,
                    reason="no_messages_detected",
                )
                raise ScrapeError(
                    "No se detectaron correos en la bandeja. "
                    f"Revisá selectores con debug-selectors. Screenshot: {screenshot}. Dump: {dump_path}"
                )
            logger.info("Correos detectados en inbox: %s", len(messages))
            return messages[: self.settings.max_emails_to_check]
        except LoginRequiredError:
            raise
        except Exception as exc:
            screenshot = self.save_screenshot(page, reason="scrape_error")
            logger.exception("Falló el scraping de Zoho. Screenshot: %s", screenshot)
            if isinstance(exc, ScrapeError):
                raise
            raise ScrapeError(f"Falló el scraping de Zoho. Screenshot: {screenshot}") from exc

    def debug_selectors(self) -> list[MailMessage]:
        session = self.open(force_visible=True)
        try:
            self.ensure_logged_in(session.page)
            candidates = self._collect_candidate_rows(session.page)
            screenshot, dump_path = self.save_debug_artifacts(
                session.page,
                candidates,
                reason="debug_selectors",
            )
            messages = parse_message_candidates(candidates)
            for index, message in enumerate(messages[: self.settings.max_emails_to_check], start=1):
                print(f"[{index}] {message.sender} | {message.subject} | {message.date}")
                print(f"    snippet={message.snippet}")
                print(f"    fingerprint={message.fingerprint}")
            print(f"Screenshot: {screenshot}")
            print(f"Candidate dump: {dump_path}")
            if not messages:
                print(f"No se detectaron correos. Screenshot: {screenshot}")
            return messages
        finally:
            session.close()

    def save_screenshot(self, page: Page, *, reason: str, timestamp: str | None = None) -> Path:
        self.settings.debug_dir.mkdir(parents=True, exist_ok=True)
        timestamp = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.settings.debug_dir / f"{reason}_{timestamp}.png"
        try:
            page.screenshot(path=str(path), full_page=True)
        except Exception:
            logger.exception("No se pudo guardar screenshot de debugging.")
        return path

    def save_candidate_dump(
        self,
        candidates: list[tuple[str, str]],
        *,
        reason: str,
        timestamp: str | None = None,
    ) -> Path:
        self.settings.debug_dir.mkdir(parents=True, exist_ok=True)
        timestamp = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.settings.debug_dir / f"{reason}_{timestamp}.txt"
        lines = [f"candidate_count={len(candidates)}", ""]
        for index, (text, link) in enumerate(candidates, start=1):
            lines.append(f"--- candidate {index} ---")
            lines.append(f"link: {link}")
            lines.append(text)
            lines.append("")
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    def save_debug_artifacts(
        self,
        page: Page,
        candidates: list[tuple[str, str]],
        *,
        reason: str,
    ) -> tuple[Path, Path]:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        screenshot = self.save_screenshot(page, reason=reason, timestamp=timestamp)
        dump_path = self.save_candidate_dump(candidates, reason=reason, timestamp=timestamp)
        return screenshot, dump_path

    def _has_mail_shell(self, page: Page) -> bool:
        shell_patterns = re.compile(r"(inbox|bandeja|redactar|compose|folders|carpetas)", re.IGNORECASE)
        try:
            return page.get_by_text(shell_patterns).count() > 0
        except Exception:
            return False

    def _collect_candidate_rows(self, page: Page) -> list[tuple[str, str]]:
        locators = self._candidate_locators(page)
        candidates: list[tuple[str, str]] = []
        seen_texts: set[str] = set()

        for locator in locators:
            try:
                count = min(locator.count(), self.settings.max_emails_to_check * 4)
            except Exception:
                continue

            for index in range(count):
                item = locator.nth(index)
                text = self._safe_inner_text(item)
                if not self._looks_like_message_row(text):
                    continue
                compact = " ".join(text.split())
                if compact in seen_texts:
                    continue
                seen_texts.add(compact)
                candidates.append((text, self._extract_link(item, page.url)))
                if len(candidates) >= self.settings.max_emails_to_check:
                    return candidates

        return candidates

    def _candidate_locators(self, page: Page) -> list[Locator]:
        main = page.get_by_role("main")
        return [
            main.get_by_role("listitem"),
            main.get_by_role("row"),
            page.get_by_role("listitem"),
            page.get_by_role("row"),
            page.locator("[role='main'] [role='listitem']"),
            page.locator("[role='main'] [role='row']"),
            page.locator("[data-testid*='mail'], [data-test*='mail'], [class*='mailList'], [class*='MailList']"),
            page.locator("div[aria-label*='mail' i], div[aria-label*='correo' i]"),
        ]

    def _safe_inner_text(self, locator: Locator) -> str:
        try:
            return locator.inner_text(timeout=1_500)
        except Exception:
            return ""

    def _extract_link(self, locator: Locator, base_url: str) -> str:
        try:
            link = locator.locator("a").first().get_attribute("href", timeout=1_000)
            if link:
                return urljoin(base_url, link)
        except Exception:
            pass
        return self.settings.zoho_inbox_url

    def _looks_like_message_row(self, text: str) -> bool:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) < 2:
            return False
        joined = " ".join(lines).lower()
        blocked = [
            "zoho mail",
            "settings",
            "configuración",
            "folders",
            "carpetas",
            "streams",
            "calendar",
            "contacts",
        ]
        if any(word in joined for word in blocked) and len(lines) < 4:
            return False
        return len(joined) >= 8
