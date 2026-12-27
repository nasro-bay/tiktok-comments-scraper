"""Scrapes videos in parallel and writes one JSONL file per video."""
from __future__ import annotations

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Optional

from . import discover
from ._atomic import replace_with_retry
from .client import Comment, RequestFailed, TikTokClient, VideoComments
from .state import State

log = logging.getLogger(__name__)

# This many failed videos in a row means TikTok is probably blocking us.
MAX_CONSECUTIVE_FAILURES = 8


def write_comments(path: Path, video_id: str, username: str, comments: list[Comment]) -> int:
    """One JSON line per comment and per reply. Comments without text
    (stickers, images) are skipped. Returns the number of lines."""
    today = date.today().isoformat()
    lines = []

    def add(comment: Comment, parent_id: Optional[str]) -> None:
        if comment.text:
            lines.append(json.dumps({
                "comment_id": comment.comment_id,
                "text": comment.text,
                "video_id": video_id,
                "channel": username,
                "is_reply": parent_id is not None,
                "parent_comment_id": parent_id,
                "scrape_date": today,
            }, ensure_ascii=False) + "\n")

    for comment in comments:
        add(comment, None)
        for reply in comment.replies:
            add(reply, comment.comment_id)

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text("".join(lines), encoding="utf-8")
    replace_with_retry(tmp_path, path)
    return len(lines)


def scrape_videos(
    video_ids: list[str],
    username: str,
    state: State,
    comments_dir: Path,
    *,
    max_comments: Optional[int] = None,
    include_replies: bool = True,
    workers: int = 4,
) -> dict:
    """Scrapes every video that is not finished yet. A video whose requests
    fail is not marked as finished, so the next run tries it again."""
    pending = [v for v in video_ids if state.needs_scrape(v, max_comments, include_replies)]
    result = {"done": 0, "failed": 0, "comments": 0, "truncated": 0,
              "skipped": len(video_ids) - len(pending), "stopped_early": False}
    log.info("@%s: %d video(s) to scrape, %d already done", username, len(pending), result["skipped"])

    stop = threading.Event()

    def fetch(video_id: str) -> VideoComments:
        client = TikTokClient(include_replies=include_replies, stop=stop)
        return client.get_video_comments(video_id, max_comments)

    failures_in_a_row = 0
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        futures = {pool.submit(fetch, v): v for v in pending}
        for future in as_completed(futures):
            video_id = futures[future]
            try:
                video = future.result()
            except RequestFailed as exc:
                log.warning("  %s: failed (%s)", video_id, exc)
                result["failed"] += 1
                failures_in_a_row += 1
                if failures_in_a_row >= MAX_CONSECUTIVE_FAILURES:
                    log.error("%d videos failed in a row, TikTok is probably blocking requests. "
                              "Stopping; run the same command later to continue.", failures_in_a_row)
                    result["stopped_early"] = True
                    break
                continue
            failures_in_a_row = 0
            written = write_comments(comments_dir / f"{video_id}.jsonl", video_id, username, video.comments)
            state.mark_done(
                video_id,
                channel=username,
                comments=written,
                reported_total=video.reported_total,
                truncated=video.truncated,
                capped_at=max_comments if video.capped else None,
                replies=include_replies,
            )
            state.save()
            result["done"] += 1
            result["comments"] += written
            result["truncated"] += video.truncated
            log.info("  %s: %d comments%s", video_id, written,
                     f" (partial, TikTok reports {video.reported_total})" if video.truncated else "")
    finally:
        # Also reached on Ctrl+C: drop queued videos, make running ones give up.
        stop.set()
        pool.shutdown(wait=True, cancel_futures=True)
        state.save()
    return result


def scrape_channel(
    username: str, state: State, comments_dir: Path, *, max_videos: Optional[int] = None, **options
) -> dict:
    """Scrapes a channel's videos, or only the `max_videos` newest ones.
    Without a limit, videos found by earlier runs are included."""
    found = discover.list_channel_videos(username, max_videos)
    known = state.add_channel_videos(username, found)
    state.save()
    if not known:
        log.error("@%s: no videos found (wrong name, private channel, or blocked)", username)
    video_ids = found if max_videos and found else known
    return {"videos_found": len(found), **scrape_videos(video_ids[:max_videos], username, state, comments_dir, **options)}
