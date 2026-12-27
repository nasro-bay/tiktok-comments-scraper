"""Finds the videos of a TikTok channel with yt-dlp."""
from __future__ import annotations

import logging
import re
import subprocess
import sys
from typing import Optional

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 600
_VIDEO_URL_RE = re.compile(r"tiktok\.com/@([^/?#]+)/(?:video|photo)/(\d+)")
_CHANNEL_URL_RE = re.compile(r"tiktok\.com/@([^/?#]+)")
_USERNAME_RE = re.compile(r"@?([\w.]+)")


def parse_target(value: str) -> tuple[str, Optional[str]]:
    """Returns (username, video_id). `video_id` is None for a channel.

    Accepts @name, name, a channel URL or a video URL.
    """
    value = value.strip()
    if match := _VIDEO_URL_RE.search(value):
        return match.group(1), match.group(2)
    if match := _CHANNEL_URL_RE.search(value) or _USERNAME_RE.fullmatch(value):
        return match.group(1), None
    raise ValueError(f"Not a TikTok channel or video: {value!r}")


def list_channel_videos(username: str, max_videos: Optional[int] = None) -> list[str]:
    """Video ids of a channel, newest first. Empty if yt-dlp finds nothing."""
    cmd = [sys.executable, "-m", "yt_dlp", "--flat-playlist", "--print", "%(id)s"]
    if max_videos:
        cmd += ["--playlist-end", str(max_videos)]
    cmd.append(f"https://www.tiktok.com/@{username}")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        log.warning("@%s: listing videos timed out", username)
        return []
    if result.returncode != 0:
        log.warning("@%s: yt-dlp reported a problem: %s", username, result.stderr.strip()[-300:])
    return [line.strip() for line in result.stdout.splitlines() if line.strip().isdigit()]
