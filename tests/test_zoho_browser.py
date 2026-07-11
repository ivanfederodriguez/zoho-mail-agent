from zoho_mail_watcher.zoho_browser import ZohoBrowser


class FakePage:
    def evaluate(self, expression: str) -> str:
        assert expression == "navigator.userAgent"
        return "Mozilla/5.0 HeadlessChrome/148.0.0.0 Safari/537.36"


class FakeBrowser:
    def __init__(self) -> None:
        self.closed = False

    def new_page(self) -> FakePage:
        return FakePage()

    def close(self) -> None:
        self.closed = True


class FakeChromium:
    def __init__(self, browser: FakeBrowser) -> None:
        self.browser = browser
        self.launch_options: dict[str, object] = {}

    def launch(self, **options: object) -> FakeBrowser:
        self.launch_options = options
        return self.browser


class FakePlaywright:
    def __init__(self, chromium: FakeChromium) -> None:
        self.chromium = chromium


def test_headless_user_agent_looks_like_regular_chromium() -> None:
    browser = FakeBrowser()
    chromium = FakeChromium(browser)
    playwright = FakePlaywright(chromium)

    user_agent = ZohoBrowser._headless_user_agent(playwright)  # type: ignore[arg-type]

    assert user_agent == "Mozilla/5.0 Chrome/148.0.0.0 Safari/537.36"
    assert chromium.launch_options == {"headless": True, "channel": "chromium"}
    assert browser.closed is True
