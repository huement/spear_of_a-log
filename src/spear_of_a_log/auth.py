"""YouTube login support: grab cookies from a browser or validate a cookies.txt.

yt-dlp can read cookies straight out of a browser, but a few things make that
flaky for YouTube, so this module does the grab itself and reports clearly:

* Chromium browsers with several profiles: yt-dlp picks whichever profile's
  cookie DB was modified last, which is often NOT the signed-in one. We scan
  every profile and keep the one that is actually logged in to YouTube.
* YouTube rotates session cookies while a tab is open, so an exported
  cookies.txt goes stale quickly. When a browser is selected we re-grab
  fresh cookies right before each download.
* Only youtube.com / google.com cookies are written out, to a git-ignored
  folder, so the rest of your browser session never leaves the machine.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from http.cookiejar import Cookie
from pathlib import Path
from typing import Iterable, Optional

# Navigates up from src/spear_of_a_log/auth.py to the repo root
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COOKIE_DIR = REPO_ROOT / ".cookies"

NO_BROWSER = "none"

BROWSER_OPTIONS = [
    ("No browser (use file)", NO_BROWSER),
    ("Chrome", "chrome"),
    ("Firefox", "firefox"),
    ("Safari", "safari"),
    ("Brave", "brave"),
    ("Edge", "edge"),
    ("Chromium", "chromium"),
    ("Opera", "opera"),
    ("Vivaldi", "vivaldi"),
]

# Cookies that only exist when a Google account is signed in.
LOGIN_COOKIES = {
    "LOGIN_INFO",
    "SAPISID",
    "__Secure-1PSID",
    "__Secure-3PSID",
    "__Secure-3PAPISID",
    "SID",
}

AUTH_DOMAINS = ("youtube.com", "google.com")


@dataclass
class AuthResult:
    ok: bool
    message: str
    cookie_file: Optional[Path] = None
    logged_in: bool = False


class _CaptureLogger:
    """Minimal logger for yt_dlp.cookies that keeps warnings for display."""

    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def debug(self, message, *args, **kwargs):
        pass

    def info(self, message, *args, **kwargs):
        pass

    def warning(self, message, *args, **kwargs):
        self.warnings.append(str(message))

    def error(self, message, *args, **kwargs):
        self.errors.append(str(message))

    def progress_bar(self):
        return None


def _is_auth_domain(domain: str) -> bool:
    d = domain.lstrip(".").lower()
    return any(d == base or d.endswith("." + base) for base in AUTH_DOMAINS)


def _login_names(cookies: Iterable[Cookie]) -> set[str]:
    return {c.name for c in cookies if c.name in LOGIN_COOKIES and _is_auth_domain(c.domain)}


def _chromium_profiles(browser: str) -> list[Optional[str]]:
    """Return profile names to try for a Chromium-based browser.

    `None` means "let yt-dlp decide", used when we can't list profiles.
    """
    try:
        from yt_dlp.cookies import _get_chromium_based_browser_settings

        config = _get_chromium_based_browser_settings(browser)
    except Exception:
        return [None]

    browser_dir = Path(config["browser_dir"])
    if not config.get("supports_profiles") or not browser_dir.is_dir():
        return [None]

    profiles = []
    for child in sorted(browser_dir.iterdir()):
        if not child.is_dir():
            continue
        if (child / "Cookies").exists() or (child / "Network" / "Cookies").exists():
            profiles.append(child.name)
    # Default first, then "Profile 1", "Profile 2"...
    profiles.sort(key=lambda p: (p != "Default", p))
    return profiles or [None]


def _browser_hint(browser: str, error: str) -> str:
    err = error.lower()
    if browser == "safari":
        return ("Safari's cookies are protected by macOS. Give your terminal app "
                "Full Disk Access (System Settings > Privacy & Security), or use Firefox/Chrome.")
    if "keyring" in err or "keychain" in err or "safe storage" in err:
        return ("macOS blocked access to the browser's Safe Storage key. Run again and "
                "click 'Always Allow' on the Keychain prompt.")
    if "could not find" in err:
        return f"No {browser} cookie database found. Is {browser} installed and has it been opened?"
    if "permission" in err or "operation not permitted" in err:
        return "Permission denied reading the cookie database. Give your terminal Full Disk Access."
    if "decrypt" in err or "app-bound" in err or "dpapi" in err:
        return (f"{browser} cookies could not be decrypted. Try Firefox, or export a cookies.txt "
                "with a 'Get cookies.txt LOCALLY' style extension.")
    return "Try another browser, or export a cookies.txt file and leave the browser on 'No browser'."


def grab_browser_cookies(browser: str) -> AuthResult:
    """Pull YouTube/Google cookies out of `browser` into .cookies/<browser>.txt."""
    from yt_dlp.cookies import YoutubeDLCookieJar, extract_cookies_from_browser

    profiles = _chromium_profiles(browser) if browser not in ("firefox", "safari") else [None]

    best = None  # (logged_in_count, cookie_count, profile, cookies, logger)
    last_error = ""
    for profile in profiles:
        logger = _CaptureLogger()
        try:
            jar = extract_cookies_from_browser(browser, profile, logger)
        except Exception as e:  # noqa: BLE001 - surface any failure to the UI
            last_error = str(e) or e.__class__.__name__
            continue
        cookies = [c for c in jar if _is_auth_domain(c.domain)]
        score = (len(_login_names(cookies)), len(cookies))
        if best is None or score > best[:2]:
            best = (*score, profile, cookies, logger)

    if best is None:
        return AuthResult(False, f"Could not read {browser} cookies: {last_error}. "
                                 + _browser_hint(browser, last_error))

    login_count, cookie_count, profile, cookies, logger = best
    if cookie_count == 0:
        return AuthResult(False, f"No YouTube cookies found in {browser}. Open youtube.com in "
                                 f"{browser}, sign in, then pick the browser again.")

    COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = COOKIE_DIR / f"{browser}_youtube_cookies.txt"
    out_jar = YoutubeDLCookieJar(str(out_path))
    for c in cookies:
        out_jar.set_cookie(c)
    out_jar.save(ignore_discard=True, ignore_expires=True)
    try:
        os.chmod(out_path, 0o600)
    except OSError:
        pass

    where = f"{browser}" + (f" ({profile})" if profile and len(profiles) > 1 else "")
    failed = [w for w in logger.warnings if "decrypt" in w.lower()]
    if login_count == 0:
        msg = (f"Grabbed {cookie_count} cookies from {where}, but you are NOT signed in to "
               f"YouTube there. Sign in to youtube.com in {browser} and pick it again.")
        if failed:
            msg += f" ({failed[0]})"
        return AuthResult(True, msg, out_path, logged_in=False)

    return AuthResult(True, f"Signed in: {cookie_count} YouTube cookies from {where}.",
                      out_path, logged_in=True)


def check_cookie_file(path_str: str) -> AuthResult:
    """Validate a user-supplied cookies.txt before handing it to yt-dlp."""
    path = Path(os.path.expanduser(path_str.strip().strip("'\""))).resolve()
    if not path.is_file():
        return AuthResult(False, f"Cookies file not found: {path}")

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return AuthResult(False, f"Can't read cookies file: {e}")

    stripped = text.lstrip()
    if stripped.startswith("[") or stripped.startswith("{"):
        return AuthResult(False, "That cookies file is JSON. yt-dlp needs the Netscape "
                                 "cookies.txt format; re-export it as 'Netscape' / 'cookies.txt'.")

    names, count = set(), 0
    for line in text.splitlines():
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 7:
            return AuthResult(False, "Cookies file isn't valid Netscape format (each line needs "
                                     "7 tab-separated fields). Re-export it as cookies.txt.")
        if _is_auth_domain(parts[0]):
            count += 1
            if parts[5] in LOGIN_COOKIES:
                names.add(parts[5])

    if count == 0:
        return AuthResult(False, "Cookies file has no youtube.com cookies. Export it while on youtube.com.")
    if not names:
        return AuthResult(True, f"Cookies file has {count} YouTube cookies but no login cookies, "
                                "so it was exported while signed out.", path, logged_in=False)
    return AuthResult(True, f"Using cookies file ({count} YouTube cookies, signed in).",
                      path, logged_in=True)
