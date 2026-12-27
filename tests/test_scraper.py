"""Resume and stop behaviour, with TikTok replaced by fakes: no network."""
import json
import logging
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import requests

from tiktok_comments import scraper
from tiktok_comments.client import Comment, RequestFailed, TikTokClient, VideoComments
from tiktok_comments.state import State

IDS = [str(7000000000000000000 + i) for i in range(30)]


def video(n=1, capped=False):
    comments = [Comment(str(i), f"text {i}") for i in range(n)]
    return VideoComments(comments, reported_total=n, capped=capped, truncated=False)


class ScraperTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.state = State(self.dir / "state.json")
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def run_with(self, fetch, ids=IDS, **options):
        with mock.patch.object(TikTokClient, "get_video_comments", side_effect=fetch) as calls:
            result = scraper.scrape_videos(ids, "user", self.state, self.dir / "comments", **options)
        return result, calls.call_count

    def test_blocked_videos_are_not_marked_done(self):
        with mock.patch.object(requests.Session, "get", side_effect=requests.ConnectionError("blocked")), \
                mock.patch("tiktok_comments.client.time.sleep"):
            result = scraper.scrape_videos(IDS, "user", self.state, self.dir / "comments", workers=2)
        self.assertEqual(self.state.data["videos"], {})
        self.assertEqual(result["done"], 0)
        self.assertTrue(result["stopped_early"])

    def test_stopping_early_cancels_queued_videos(self):
        def blocked(*args):
            time.sleep(0.02)
            raise RequestFailed("blocked")

        result, calls = self.run_with(blocked, workers=2)
        self.assertTrue(result["stopped_early"])
        # 8 failures, plus what the 2 workers had already started.
        self.assertLessEqual(calls, scraper.MAX_CONSECUTIVE_FAILURES + 4)

    def test_failed_video_is_retried_and_finished_ones_are_skipped(self):
        def one_fails(video_id, _):
            if video_id == IDS[1]:
                raise RequestFailed("blocked")
            return video()

        result, _ = self.run_with(one_fails, IDS[:3])
        self.assertEqual((result["done"], result["failed"]), (2, 1))
        self.state = State(self.dir / "state.json")  # as in a new process
        result, calls = self.run_with(lambda *a: video(), IDS[:3])
        self.assertEqual((calls, result["skipped"]), (1, 2))

    def test_video_with_no_comments_is_done(self):
        self.run_with(lambda *a: video(0), IDS[:1])
        self.assertFalse(self.state.needs_scrape(IDS[0], None, True))

    def test_capped_video_is_scraped_again_with_a_higher_cap(self):
        self.run_with(lambda *a: video(5, capped=True), IDS[:1], max_comments=5)
        self.assertFalse(self.state.needs_scrape(IDS[0], 5, True))
        self.assertTrue(self.state.needs_scrape(IDS[0], 10, True))
        self.assertTrue(self.state.needs_scrape(IDS[0], None, True))
        self.assertFalse(self.state.needs_scrape(IDS[0], None, False))  # would lose the replies

    def test_video_done_without_replies_is_scraped_again_with_them(self):
        self.run_with(lambda *a: video(), IDS[:1], include_replies=False)
        self.assertFalse(self.state.needs_scrape(IDS[0], None, False))
        self.assertTrue(self.state.needs_scrape(IDS[0], None, True))

    def test_output_has_one_line_per_comment_and_reply(self):
        comments = [Comment("1", "hello", 1, [Comment("2", "مرحبا")]), Comment("3", "")]
        path = self.dir / "out.jsonl"
        self.assertEqual(scraper.write_comments(path, "9", "user", comments), 2)
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["text"], r["is_reply"], r["parent_comment_id"]) for r in rows],
                         [("hello", False, None), ("مرحبا", True, "1")])

    def test_max_videos_ignores_older_known_videos(self):
        self.state.add_channel_videos("user", IDS)
        with mock.patch.object(scraper.discover, "list_channel_videos", return_value=IDS[:2]), \
                mock.patch.object(TikTokClient, "get_video_comments", side_effect=lambda *a: video()) as calls:
            scraper.scrape_channel("user", self.state, self.dir / "comments", max_videos=2)
        self.assertEqual(calls.call_count, 2)


if __name__ == "__main__":
    unittest.main()
