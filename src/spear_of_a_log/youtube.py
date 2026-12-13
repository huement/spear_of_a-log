import re
from pathlib import Path
from typing import List, Optional, Tuple
from youtube_transcript_api import YouTubeTranscriptApi
from textual.containers import Horizontal
from textual.widgets import Checkbox, Input, Label, Select, TabPane

from spear_of_a_log.auth import (
    BROWSER_OPTIONS,
    NO_BROWSER,
    check_cookie_file,
    grab_browser_cookies,
)
from spear_of_a_log.runtime import challenge_args

# Kept for hosts that embed Spear (e.g. PyWocky's Spear pane).
YT_BROWSER_OPTIONS = BROWSER_OPTIONS

AUTH_HINT = (
    "Tip: age-restricted / sign-in / members-only videos need cookies. "
    "Pick the browser you're signed in to YouTube with, or set a cookies.txt path "
    "(export it from a private window, then close that window)."
)

_AUTH_ERROR_NEEDLES = (
    "sign in to confirm",
    "login required",
    "confirm your age",
    "age-restricted",
    "age restricted",
    "cookies are no longer valid",
    "members-only",
    "join this channel",
    "private video",
    "inappropriate for some users",
)


def looks_like_auth_error(text: str) -> bool:
    """True when yt-dlp output suggests sign-in / age-gate / cookie issues."""
    lower = text.lower()
    return any(needle in lower for needle in _AUTH_ERROR_NEEDLES)


def append_ytdlp_cookie_args(
    cmd: List[str],
    cookies_file: str = "",
    browser: str = NO_BROWSER,
) -> str:
    """Append yt-dlp login + JS-challenge args to `cmd`; return a status message.

    A browser choice wins: its YouTube cookies are grabbed fresh into
    .cookies/ (YouTube rotates them, so an old export goes stale). Otherwise a
    cookies.txt path is validated and used. Blocking: call via asyncio.to_thread
    from async code, since macOS may show a Keychain prompt.
    """
    cmd.extend(challenge_args())
    browser = (browser or NO_BROWSER).strip().lower()
    if browser != NO_BROWSER:
        result = grab_browser_cookies(browser)
        if result.ok and result.cookie_file:
            cmd.extend(["--cookies", str(result.cookie_file)])
            return result.message
        # Let yt-dlp try directly as a last resort.
        cmd.extend(["--cookies-from-browser", browser])
        return result.message
    if (cookies_file or "").strip():
        result = check_cookie_file(cookies_file)
        if result.ok and result.cookie_file:
            cmd.extend(["--cookies", str(result.cookie_file)])
        return result.message
    return "No login set: only public videos will work."


def extract_video_id(url: str) -> Optional[str]:
    """Extracts YouTube 11-character video ID from various URL formats."""
    match = re.search(r"(?:v=|\/|embed\/|shorts\/)([0-9A-Za-z_-]{11})", url)
    return match.group(1) if match else None


def download_and_filter_transcript(
    video_id: str,
    out_path: Path,
    start_sec: Optional[float] = None,
    end_sec: Optional[float] = None,
    buffer_sec: float = 2.0,
) -> Tuple[bool, str]:
    """
    Downloads transcript for video_id. If start_sec and end_sec are provided,
    trims the transcript with a safety buffer applied to both ends.
    """
    try:
        api = YouTubeTranscriptApi()
        
        # New API method in youtube-transcript-api v1.0+
        if hasattr(api, "fetch"):
            fetched = api.fetch(video_id)
            if hasattr(fetched, "to_raw_data"):
                transcript_list = fetched.to_raw_data()
            else:
                transcript_list = [
                    {
                        "text": getattr(item, "text", item.get("text") if isinstance(item, dict) else ""),
                        "start": getattr(item, "start", item.get("start") if isinstance(item, dict) else 0),
                        "duration": getattr(item, "duration", item.get("duration") if isinstance(item, dict) else 0),
                    }
                    for item in fetched
                ]
        # Legacy fallback
        elif hasattr(api, "get_transcript"):
            transcript_list = api.get_transcript(video_id)
        else:
            transcript_list = YouTubeTranscriptApi.get_transcript(video_id)

    except Exception as e:
        return False, f"Failed to retrieve transcript: {str(e)}"

    if start_sec is not None and end_sec is not None and end_sec > start_sec:
        padded_start = max(0.0, start_sec - buffer_sec)
        padded_end = end_sec + buffer_sec
        filtered = [
            entry
            for entry in transcript_list
            if (entry["start"] + entry["duration"]) >= padded_start
            and entry["start"] <= padded_end
        ]
    else:
        filtered = transcript_list

    if not filtered:
        return False, "No transcript entries found for the specified range."

    try:
        with open(out_path, "w", encoding="utf-8") as f:
            for entry in filtered:
                t = int(entry["start"])
                m, s = divmod(t, 60)
                h, m = divmod(m, 60)
                timecode = f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
                f.write(f"[{timecode}] {entry['text']}\n")
        return True, f"Saved transcript ({len(filtered)} entries) -> {out_path.name}"
    except Exception as e:
        return False, f"Failed to write transcript file: {str(e)}"


def compose_youtube_tab(
    last_yt_url: str = "",
    auth_browser: str = NO_BROWSER,
    cookies_file: str = "",
) -> TabPane:
    """Generates the YouTube UI Tab Pane."""
    if auth_browser not in {value for _, value in BROWSER_OPTIONS}:
        auth_browser = NO_BROWSER
    return TabPane(
        "YOUTUBE",
        Label("YouTube Video URL:", classes="field-label"),
        Input(
            value=last_yt_url,
            placeholder="https://www.youtube.com/watch?v=...",
            id="yt-url-input",
        ),
        # Login: pick a browser to grab cookies from, OR point at a cookies.txt
        Horizontal(
            Horizontal(
                Label("Auth:", classes="half-label"),
                Select(
                    options=BROWSER_OPTIONS,
                    value=auth_browser,
                    id="yt-auth-browser",
                    classes="half-widget",
                    allow_blank=False,
                ),
                classes="half",
            ),
            Horizontal(
                Label("Cookies:", classes="half-label"),
                Input(
                    value=cookies_file,
                    placeholder="~/Downloads/cookies.txt",
                    id="yt-cookies-file",
                    classes="half-widget",
                ),
                classes="half",
            ),
            classes="row-half",
        ),
        Label("Login: none (public videos only)", id="yt-auth-status", classes="auth-status"),
        Horizontal(
            Label("Recode Video:", classes="col-label"),
            Checkbox(value=True, id="yt-recode-chk", classes="col-widget"),
            Select(
                options=[("MP4", "mp4")],
                value="mp4",
                id="yt-recode-fmt",
                classes="col-widget",
                allow_blank=False,
            ),
            classes="row-3col",
        ),
        Horizontal(
            Label("Max Resolution:", classes="col-label"),
            Select(
                options=[
                    ("1080p", "1080"),
                    ("720p", "720"),
                    ("480p", "480"),
                    ("Best Available", "max"),
                ],
                value="720",
                id="yt-res-select",
                classes="col-widget",
                allow_blank=False,
            ),
            classes="row-3col",
        ),
        # New row with Include and No Video options
        Horizontal(
            Label("Transcript?:", classes="col-label"),
            Checkbox("Include", value=False, id="yt-transcript-inc", classes="col-widget"),
            Checkbox("No Video", value=False, id="yt-transcript-novideo", classes="col-widget"),
            classes="row-3col",
        ),
        Horizontal(
            Label("Audio Only:", classes="col-label"),
            Checkbox(value=False, id="yt-audio-only-chk", classes="col-widget"),
            Select(
                options=[("MP3", "mp3"), ("WAV", "wav"), ("M4A", "m4a")],
                value="mp3",
                id="yt-audio-fmt",
                classes="col-widget",
                allow_blank=False,
            ),
            classes="row-3col",
        ),
        Label("Start Time (HH : MM : SS) - \\[Leave blank for FULL video]:", classes="field-label"),
        Horizontal(
            Input(value="", placeholder="HH", id="yt-start-h", classes="time-input", max_length=2),
            Input(value="", placeholder="MM", id="yt-start-m", classes="time-input", max_length=2),
            Input(value="", placeholder="SS", id="yt-start-s", classes="time-input", max_length=2),
            classes="time-container",
        ),
        Label("End Time (HH : MM : SS) - \\[Leave blank for FULL video]:", classes="field-label"),
        Horizontal(
            Input(value="", placeholder="HH", id="yt-end-h", classes="time-input", max_length=2),
            Input(value="", placeholder="MM", id="yt-end-m", classes="time-input", max_length=2),
            Input(value="", placeholder="SS", id="yt-end-s", classes="time-input", max_length=2),
            classes="time-container",
        ),
        Label("Output Filename (text only):", classes="field-label"),
        Input(value="yt_clip", placeholder="e.g. yt_clip", id="yt-out-input"),
        id="tab-youtube",
    )