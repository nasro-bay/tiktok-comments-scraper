"""TikTokClient against a fake server: no network."""
import unittest
from unittest import mock

import requests

from tiktok_comments.client import COMMENTS_URL, RequestFailed, TikTokClient


class FakeResponse:
    def __init__(self, data=None, status=200):
        self.data, self.status = data, status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))

    def json(self):
        if self.data is None:
            raise ValueError("empty body")
        return self.data


def page(comments, cursor=0, has_more=0, total=0):
    return FakeResponse({"status_code": 0, "comments": comments, "cursor": cursor,
                         "has_more": has_more, "total": total})


def raw(cid, replies=0):
    return {"cid": cid, "text": f"text {cid}", "reply_comment_total": replies}


class ClientTests(unittest.TestCase):
    def fetch(self, comment_pages, reply_pages=None, max_comments=None, **options):
        """Pages are dicts: cursor -> FakeResponse. Like TikTok, the fake
        answers with an empty page after the last one."""
        def get(session, url, params, timeout):
            pages = comment_pages if url == COMMENTS_URL else reply_pages
            return pages.get(params["cursor"], page([]))

        client = TikTokClient(delay=0, **options)
        with mock.patch.object(requests.Session, "get", get), mock.patch("time.sleep"):
            return client.get_video_comments("1", max_comments)

    def test_collects_every_page(self):
        video = self.fetch({0: page([raw("a")], 50, 1, 2), 50: page([raw("b")], 100, 0, 2)})
        self.assertEqual([c.comment_id for c in video.comments], ["a", "b"])
        self.assertFalse(video.truncated)

    def test_video_without_comments_is_not_a_failure(self):
        video = self.fetch({0: FakeResponse({"status_code": 0, "comments": None})})
        self.assertEqual(video.comments, [])
        self.assertFalse(video.truncated)

    def test_failed_requests_raise(self):
        for name, response in {
            "http error": FakeResponse(status=403),
            "empty body": FakeResponse(None),
            "error status": FakeResponse({"status_code": 8, "comments": None}),
        }.items():
            with self.subTest(name), self.assertRaises(RequestFailed):
                self.fetch({0: response})

    def test_failure_on_a_later_page_raises(self):
        with self.assertRaises(RequestFailed):
            self.fetch({0: page([raw("a")], 50, 1, 80), 50: FakeResponse(status=403)})

    def test_reply_failure_raises(self):
        with self.assertRaises(RequestFailed):
            self.fetch({0: page([raw("a", replies=1)], 1, 0, 2)}, {0: FakeResponse(status=403)})

    def test_temporary_error_is_retried(self):
        answers = [requests.ConnectionError("reset"), page([raw("a")], 1, 0, 1)]
        with mock.patch.object(requests.Session, "get", side_effect=answers), mock.patch("time.sleep"):
            video = TikTokClient(delay=0).get_video_comments("1")
        self.assertEqual(len(video.comments), 1)

    def test_short_reply_page_is_not_the_last_one(self):
        video = self.fetch(
            {0: page([raw("a", replies=3)], 1, 0, 4)},
            {0: page([raw("r1"), raw("r2")], 2, 1), 2: page([raw("r3")], 3, 0)},
        )
        self.assertEqual([r.comment_id for r in video.comments[0].replies], ["r1", "r2", "r3"])
        self.assertFalse(video.truncated)  # the reported total counts replies

    def test_page_after_has_more_0_is_still_read(self):
        video = self.fetch({0: page([raw("a")], 50, 0, 60), 50: page([raw("b")], 100, 0, 60)})
        self.assertEqual(len(video.comments), 2)

    def test_truncated_when_tiktok_stops_before_its_total(self):
        video = self.fetch({0: page([raw("a")], 50, 0, 60), 50: page([], 50, 0, 60)})
        self.assertTrue(video.truncated)

    def test_without_replies_known_replies_are_not_counted_as_missing(self):
        video = self.fetch({0: page([raw("a", replies=5)], 6, 0, 6)}, include_replies=False)
        self.assertFalse(video.truncated)

    def test_max_comments_also_limits_the_first_page(self):
        video = self.fetch({0: page([raw("a"), raw("b"), raw("c")], 3, 0, 3)}, max_comments=2)
        self.assertEqual(len(video.comments), 2)
        self.assertTrue(video.capped)

    def test_max_comments_not_reached_is_not_capped(self):
        video = self.fetch({0: page([raw("a")], 1, 0, 1)}, max_comments=2)
        self.assertFalse(video.capped)


if __name__ == "__main__":
    unittest.main()
