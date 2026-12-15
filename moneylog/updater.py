"""Check GitHub Releases for a newer .exe and swap it in place of the running one."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.request import Request, urlopen

API = "https://api.github.com/repos/dnextreme88/money-log-importer/releases/latest"
HEADERS = {"User-Agent": "money-log-importer", "Accept": "application/vnd.github+json"}


def parse_version(v: str) -> tuple[int, int]:
    """'V2.1' -> (2, 1); anything else (a local 'dev' build) -> (0, 0)."""
    m = re.fullmatch(r"[Vv]?(\d+)\.(\d+)", v.strip())
    return (int(m[1]), int(m[2])) if m else (0, 0)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def pick(release: dict) -> tuple[str, str | None, str]:
    """(tag, .exe download url or None, release page url) from the GitHub API's release JSON."""
    exe = next((a["browser_download_url"] for a in release.get("assets", []) if a["name"].lower().endswith(".exe")), None)
    return release["tag_name"], exe, release["html_url"]


def latest_release() -> tuple[str, str | None, str]:
    """Raises urllib.error.URLError when offline, HTTPError 404 when there is no release yet."""
    with urlopen(Request(API, headers=HEADERS), timeout=10) as r:
        return pick(json.load(r))


def _paths() -> tuple[Path, Path, Path]:
    exe = Path(sys.executable)
    return exe, exe.with_name(exe.name + ".new"), exe.with_name(exe.name + ".old")


def install(url: str, progress=lambda done, total: None) -> Path:
    """Download the new .exe next to the running one and swap it in; the old one is kept until it's in place.

    progress(bytes_done, bytes_total) is called after each chunk; total is 0 when the server doesn't say."""
    exe, new, old = _paths()
    try:
        with urlopen(Request(url, headers={"User-Agent": HEADERS["User-Agent"]}), timeout=60) as r, open(new, "wb") as f:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(64 * 1024):
                f.write(chunk)
                done += len(chunk)
                progress(done, total)
        old.unlink(missing_ok=True)
        exe.rename(old)  # Windows allows renaming a running .exe, just not overwriting it
        try:
            new.rename(exe)
        except OSError:
            old.rename(exe)
            raise
    finally:
        new.unlink(missing_ok=True)
    return exe


def cleanup_old():
    """Remove the previous .exe left behind by an update."""
    if getattr(sys, "frozen", False):
        try:
            _paths()[2].unlink(missing_ok=True)
        except OSError:
            pass  # still closing; removed on the next start
