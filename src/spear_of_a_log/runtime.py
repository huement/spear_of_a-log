"""Work out how to run yt-dlp so YouTube's JS challenges can be solved.

Since late 2025 yt-dlp needs two extra pieces for YouTube, or it prints
"n challenge solving failed: Some formats may be missing":

1. A JavaScript runtime. Deno is used by default; Node/Bun only when passed
   with --js-runtimes.
2. The challenge solver scripts (the `yt-dlp-ejs` package, pulled in by
   `yt-dlp[default]`). Without them, --remote-components can fetch them.

The old app ran whatever `yt-dlp` was first on PATH (often an outdated
Homebrew/pipx copy without either piece). Now we run the yt-dlp installed in
this project's venv (pinned in pyproject with the `default` and `deno`
extras) and point it at a runtime explicitly.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

VENV_BIN = Path(sys.executable).parent


def has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def subprocess_env() -> dict:
    """Env for child processes, with the venv's bin (deno lives there) on PATH."""
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(VENV_BIN), env.get("PATH", "")])
    return env


def _which(name: str) -> str | None:
    return shutil.which(name, path=subprocess_env()["PATH"])


def ytdlp_base_cmd() -> list[str]:
    """Prefer the venv's yt-dlp module; fall back to yt-dlp on PATH."""
    if has_module("yt_dlp"):
        return [sys.executable, "-m", "yt_dlp"]
    return [_which("yt-dlp") or "yt-dlp"]


def ytdlp_version() -> str | None:
    if has_module("yt_dlp"):
        try:
            from yt_dlp.version import __version__

            return __version__
        except Exception:
            return None
    return None


def js_runtime() -> tuple[str, str] | None:
    """Return (runtime_name, path) for the first JS runtime found."""
    for name in ("deno", "node", "bun"):
        path = _which(name)
        if path:
            return name, path
    return None


def challenge_args() -> list[str]:
    """yt-dlp flags that enable YouTube n/sig challenge solving."""
    args: list[str] = []
    runtime = js_runtime()
    if runtime:
        name, path = runtime
        args += ["--js-runtimes", f"{name}:{path}"]
    if not has_module("yt_dlp_ejs"):
        # Solver scripts aren't installed locally; let yt-dlp fetch them.
        args += ["--remote-components", "ejs:github"]
    return args
