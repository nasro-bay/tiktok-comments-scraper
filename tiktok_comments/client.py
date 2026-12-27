"""Fetches comments and replies from TikTok's web endpoints.

Derived from https://github.com/romysaputrasihananda/tiktok-comment-scrapper
(MIT, Copyright (c) 2023 romysaputrasihananda). See LICENSE.

These endpoints are not an official API: they can change or block without
notice. A request that fails raises `RequestFailed`, so a blocked video is
never mistaken for a video that has no comments.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Optional

import requests

COMMENTS_URL = "https://www.tiktok.com/api/comment/list/"
REPLIES_URL = "https://www.tiktok.com/api/comment/list/reply/"
PAGE_SIZE = 50
MAX_ATTEMPTS = 3
TIMEOUT_SECONDS = 12

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.tiktok.com/",
    "Origin": "https://www.tiktok.com",
}


class RequestFailed(RuntimeError):
    """TikTok did not return a usable answer (blocked, network error, ...)."""


@dataclass
class Comment:
    comment_id: str
    text: str
    reply_count: int = 0
    replies: list["Comment"] = field(default_factory=list)


@dataclass
class VideoComments:
    comments: list[Comment]
    reported_total: int  # TikTok's own count: top-level comments + replies
    capped: bool  # stopped because of max_comments
    truncated: bool  # TikTok stopped before its own total was reached


class TikTokClient:
    def __init__(
        self,
        include_replies: bool = True,
        reply_workers: int = 4,
        delay: float = 0.05,
        stop: Optional[threading.Event] = None,
    ):
        self.include_replies = include_replies
        self.reply_workers = reply_workers
        self.delay = delay
        self._stop = stop or threading.Event()
        self._session = requests.Session()
        self._session.headers.update(HEADERS)

    def _get(self, url: str, params: dict) -> dict:
        error: Exception | str = "stopped"
        for attempt in range(MAX_ATTEMPTS):
            if self._stop.is_set():
                break
            if attempt:
                time.sleep(0.5 * 2**attempt)
            try:
                response = self._session.get(url, params={"aid": 1988, **params}, timeout=TIMEOUT_SECONDS)
                response.raise_for_status()
                data = response.json()  # a blocked request is often an empty 200, which fails here
            except (requests.RequestException, ValueError) as exc:
                error = exc
                continue
            if isinstance(data, dict) and data.get("status_code") == 0:
                return data
            error = f"unexpected answer: {str(data)[:200]}"
        raise RequestFailed(str(error))

    @staticmethod
    def _parse(raw: dict) -> Comment:
        return Comment(
            comment_id=str(raw.get("cid") or ""),
            text=raw.get("text") or "",
            reply_count=int(raw.get("reply_comment_total") or 0),
        )

    def get_replies(self, video_id: str, comment_id: str) -> list[Comment]:
        """All replies to one comment. Pages are often shorter than PAGE_SIZE
        even when more follow, so only `has_more` tells when to stop."""
        replies: dict[str, Comment] = {}
        cursor = 0
        while True:
            data = self._get(
                REPLIES_URL,
                {"item_id": video_id, "comment_id": comment_id, "count": PAGE_SIZE, "cursor": cursor},
            )
            for raw in data.get("comments") or []:
                reply = self._parse(raw)
                replies.setdefault(reply.comment_id, reply)
            next_cursor = int(data.get("cursor") or 0)
            if not data.get("has_more") or next_cursor <= cursor:
                return list(replies.values())
            cursor = next_cursor
            time.sleep(self.delay)

    def get_video_comments(self, video_id: str, max_comments: Optional[int] = None) -> VideoComments:
        """All comments of one video. `max_comments` limits top-level comments."""
        found: dict[str, Comment] = {}
        cursor = 0
        total = 0
        while True:
            data = self._get(COMMENTS_URL, {"aweme_id": video_id, "count": PAGE_SIZE, "cursor": cursor})
            page = data.get("comments") or []  # null when the video has none or does not exist
            if not page:
                more = False
                break
            for raw in page:
                comment = self._parse(raw)
                found.setdefault(comment.comment_id, comment)
            total = max(total, int(data.get("total") or 0))
            next_cursor = int(data.get("cursor") or 0)
            # has_more can be 0 while the next page still has comments, so
            # `total` is checked as well.
            more = next_cursor > cursor and bool(data.get("has_more") or next_cursor < total)
            if not more or (max_comments is not None and len(found) >= max_comments):
                break
            cursor = next_cursor
            time.sleep(self.delay)

        comments = list(found.values())
        capped = False
        if max_comments is not None:
            capped = more or len(comments) > max_comments
            comments = comments[:max_comments]

        if self.include_replies:
            with_replies = [c for c in comments if c.reply_count]
            with ThreadPoolExecutor(max_workers=self.reply_workers) as pool:
                for comment, replies in zip(
                    with_replies, pool.map(lambda c: self.get_replies(video_id, c.comment_id), with_replies)
                ):
                    comment.replies = replies

        reached = sum(1 + (len(c.replies) if self.include_replies else c.reply_count) for c in comments)
        return VideoComments(
            comments=comments,
            reported_total=total,
            capped=capped,
            truncated=not capped and total > reached,
        )
