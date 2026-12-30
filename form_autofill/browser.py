"""Drive the portal with Playwright: fill one row, submit, and classify the outcome.

The important safety rule: once the submit button has been pressed, a failure to see
a clear confirmation or error is NEVER treated as a plain failure. It becomes
NEEDS_CHECK, because the portal may well have accepted the data. The tool never
retries that row on its own, so it cannot create a duplicate record.
"""
from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .config import Config, FieldSpec
from .models import ERROR, NEEDS_CHECK, REJECTED, SUBMITTED, DRY_RUN, RowResult
from .rows import Row, is_truthy

VIEWPORT = {"width": 1100, "height": 800}
# Quiet-startup flags for a managed browser profile.
PROFILE_FLAGS = [
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-sync",
    "--disable-background-networking",
    "--disable-component-update",
    "--metrics-recording-only",
    "--disable-gpu-sandbox",
]
# Stop Chrome pausing a visible window that sits behind other windows (Playwright waits on
# animation frames, which a hidden window never produces, so every action would time out).
KEEP_AWAKE_FLAGS = ["--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                    "--disable-background-timer-throttling", "--disable-features=CalculateNativeWinOcclusion"]


class BrowserSetupError(Exception):
    """The browser could not be started (usually: Chromium not installed)."""


def _describe(exc: Exception) -> str:
    """First line of a Playwright error, plus the most useful line of its call log (the reason)."""
    lines = [ln.strip() for ln in str(exc).strip().splitlines() if ln.strip()]
    if not lines:
        return type(exc).__name__
    head = lines[0]
    reasons = ("intercepts pointer events", "not visible", "not enabled", "not stable",
               "outside of the viewport", "did not find", "strict mode violation", "waiting for")
    detail = [ln.lstrip("- ").strip() for ln in lines[1:] if any(r in ln for r in reasons)]
    return f"{head} | {detail[-1][:160]}" if detail else head


class FormFiller:
    def __init__(
        self,
        config: Config,
        screenshot_dir: Path,
        *,
        url: str | None = None,
        headed: bool = False,
        slow_mo: int = 0,
        video_dir: Path | None = None,
        row_pause: int = 0,
        browser: str = "chromium",
        persistent: bool | None = None,
        browser_path: str | None = None,
        zoom: int = 100,
        viewport: tuple[int, int] = (VIEWPORT["width"], VIEWPORT["height"]),
    ) -> None:
        self.config = config
        self.url = url or config.portal.url
        self.screenshot_dir = screenshot_dir
        self.headed = headed
        self.slow_mo = slow_mo
        self.video_dir = video_dir
        self.row_pause = row_pause
        self.browser = browser
        self.browser_path = browser_path
        self.zoom = zoom
        self.viewport = viewport
        # Edge/Chrome use a normal temporary profile. Company-managed browsers often block the
        # separate 'private' contexts Playwright otherwise creates, which breaks new_page().
        self.persistent = (browser != "chromium") if persistent is None else persistent
        self._pw = None
        self._browser = None
        self._context = None
        self._profile: str | None = None

    # -- lifecycle (browser starts on first use, so bad rows never launch one) --
    def _start(self) -> None:
        if self._context is not None:
            return
        self._pw = sync_playwright().start()
        launch: dict = {"headless": not self.headed, "slow_mo": self.slow_mo}
        if self.browser_path:                 # a browser file the user downloaded themselves
            launch["executable_path"] = self.browser_path
        elif self.browser != "chromium":      # use Edge or Chrome already installed on this PC
            launch["channel"] = self.browser
        size = {"width": self.viewport[0], "height": self.viewport[1]}
        context_opts: dict = {"viewport": size}
        window_args = list(KEEP_AWAKE_FLAGS) if self.headed else []
        if self.video_dir:
            self.video_dir.mkdir(parents=True, exist_ok=True)
            context_opts.update(record_video_dir=str(self.video_dir), record_video_size=size)
        try:
            if self.persistent:
                 if self.user_data_dir:
                    self.user_data_dir.mkdir(parents=True, exist_ok=True)
                    self._profile = str(self.user_data_dir)
                    self._owns_profile = False
            else:
                    self._profile = tempfile.mkdtemp(prefix="form_autofill_")
                    self._owns_profile = True
            self._context = self._pw.chromium.launch_persistent_context(
                self._profile, args=PROFILE_FLAGS + window_args, **launch, **context_opts
                )
        except PlaywrightError as exc:
            self.close()
            text = str(exc)
            if self._profile and self._owns_profile:
                shutil.rmtree(self._profile, ignore_errors=True)
                self._profile = None
                self._owns_profile = False
            if self.browser_path and "doesn't exist" in text:
                raise BrowserSetupError(f"No browser file found at: {self.browser_path}") from None
            if "Executable doesn't exist" in text:
                raise BrowserSetupError(
                    "Playwright's Chromium is not installed. Either run:  playwright install chromium\n"
                    "or, if downloads are blocked, use the browser already on this PC:  --browser msedge"
                ) from None
            if self.browser != "chromium" and "not found" in text.lower():
                raise BrowserSetupError(
                    f"Browser '{self.browser}' was not found on this PC. Try --browser msedge or --browser chrome."
                ) from None
            raise BrowserSetupError(f"Could not start the browser: {_describe(exc)}") from None

    def close(self) -> None:
        for closer in (
            lambda: self._context and self._context.close(),   # finalises the video file
            lambda: self._browser and self._browser.close(),
            lambda: self._pw and self._pw.stop(),
        ):
            try:
                closer()
            except Exception:
                pass
        self._context = self._browser = self._pw = None
        if self._profile:                       # Windows may hold files briefly, so do not fail on cleanup
            shutil.rmtree(self._profile, ignore_errors=True)
            self._profile = None

    def __enter__(self) -> "FormFiller":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    # -- one row --
    def submit_row(self, row: Row, *, dry_run: bool = False) -> RowResult:
        """Fill and submit one row. Failures BEFORE submit are retried on a fresh page, because
        nothing has been sent yet. Anything after submit is never repeated."""
        attempts = self.config.portal.fill_attempts
        result = self._submit_once(row, dry_run)
        for _ in range(attempts - 1):
            if result.status != ERROR:
                break
            result = self._submit_once(row, dry_run)
            result.message += f" (after {attempts} attempts)"
        return result

    def _submit_once(self, row: Row, dry_run: bool) -> RowResult:
        self._start()
        portal = self.config.portal
        page = self._context.new_page()
        page.set_default_timeout(portal.timeout_ms)
        clicked = False
        result = RowResult(row.excel_row, row.key, ERROR)
        try:
            self._open(page)
            # A slow laptop or network can take a while to draw the form. Wait for it explicitly,
            # with a generous limit, so the short per-action timeout only covers the actions.
            ready = portal.load_timeout_ms or portal.timeout_ms * 3
            page.wait_for_selector(self.config.fields[0].selector, state="visible", timeout=ready)
            if self.zoom != 100:
                page.evaluate(f"document.documentElement.style.zoom = '{self.zoom / 100}'")
            for spec in self.config.fields:
                self._fill(page, spec, row.values[spec.column])

            if dry_run:
                result.status = DRY_RUN
                result.message = "Form filled, not submitted (dry run)"
                result.screenshot = self._screenshot(page, row, result.status)
                return result

            page.click(portal.submit_selector)
            clicked = True

            success = page.locator(portal.success_selector)
            failure = page.locator(portal.error_selector)
            page.locator(f"{portal.success_selector}, {portal.error_selector}").first.wait_for(
                state="visible"
            )

            if success.count() and success.first.is_visible():
                result.status = SUBMITTED
                if portal.reference_selector:
                    ref = page.locator(portal.reference_selector)
                    if ref.count():
                        result.reference = ref.first.inner_text().strip()
                result.message = "Confirmed by portal"
            else:
                texts = [" ".join(t.split()) for t in failure.all_inner_texts()]
                unique = list(dict.fromkeys(t for t in texts if t))
                result.status = REJECTED
                result.message = "; ".join(unique) or "Portal showed an error with no text"
                result.screenshot = self._screenshot(page, row, result.status)
            return result

        except Exception as exc:  # Playwright timeouts, missing selectors, page crashes
            detail = _describe(exc)
            if clicked:
                result.status = NEEDS_CHECK
                result.message = (
                    f"Submit was pressed but the outcome is unknown ({detail}). "
                    "Check the portal before running this row again."
                )
            else:
                result.status = ERROR
                result.message = f"Could not complete the form before submitting: {detail}"
            result.screenshot = self._screenshot(page, row, result.status)
            return result
        finally:
            if self.row_pause:
                try:
                    page.wait_for_timeout(self.row_pause)   # leave the result on screen
                except Exception:
                    pass
            page.close()
            self._keep_video(page, row)

    def _keep_video(self, page, row: Row) -> None:
        """Rename the recording to row<N>.webm so each row has its own evidence clip."""
        if not self.video_dir or page.video is None:
            return
        try:
            page.video.save_as(str(self.video_dir / f"row{row.excel_row:03d}.webm"))
            page.video.delete()
        except Exception:
            pass

    def _open(self, page) -> None:
        retries = self.config.portal.nav_retries
        for attempt in range(retries + 1):
            try:
                page.goto(self.url, wait_until="domcontentloaded")
                return
            except PlaywrightError:
                if attempt == retries:
                    raise
                time.sleep(1.0)   # safe to retry: nothing has been submitted yet

    @staticmethod
    def _fill(page, spec: FieldSpec, value: str) -> None:
        control = page.locator(spec.selector)
        if spec.type == "checkbox":
            control.set_checked(is_truthy(value))
        elif not value:
            return                                   # leave optional fields untouched
        elif spec.type == "select":
            control.select_option(label=value)
        else:                                        # text and date (ISO text)
            control.fill(value)

    def _screenshot(self, page, row: Row, status: str) -> str:
        try:
            self.screenshot_dir.mkdir(parents=True, exist_ok=True)
            name = f"row{row.excel_row:03d}_{status.lower()}.png"
            page.screenshot(path=str(self.screenshot_dir / name), full_page=True)
            return name
        except Exception:
            return ""
