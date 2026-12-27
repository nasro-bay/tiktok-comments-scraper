"""Progress saved in one JSON file, so an interrupted run can be resumed."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from ._atomic import replace_with_retry


class State:
    def __init__(self, path: Path):
        self.path = path
        self.data: dict = {"channels": {}, "videos": {}}
        if path.exists():
            self.data.update(json.loads(path.read_text(encoding="utf-8")))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        replace_with_retry(tmp_path, self.path)

    def add_channel_videos(self, username: str, video_ids: list[str]) -> list[str]:
        """Adds newly found videos and returns every known video of the channel."""
        known = self.data["channels"].setdefault(username, {"video_ids": []})["video_ids"]
        seen = set(known)
        known.extend(v for v in video_ids if v not in seen)
        return list(known)

    def mark_done(self, video_id: str, **info) -> None:
        self.data["videos"][video_id] = info

    def needs_scrape(self, video_id: str, max_comments: Optional[int], include_replies: bool) -> bool:
        """True if the video was never finished, or if it was finished with
        narrower options (a comment cap, no replies) than the ones asked now."""
        done = self.data["videos"].get(video_id)
        if done is None:
            return True
        unlimited = float("inf")
        old = (done["capped_at"] or unlimited, done["replies"])
        new = (max_comments or unlimited, include_replies)
        return new != old and new[0] >= old[0] and new[1] >= old[1]
