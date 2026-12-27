import logging
import subprocess
import unittest
from unittest import mock

from tiktok_comments.discover import list_channel_videos, parse_target


class ParseTargetTests(unittest.TestCase):
    def test_accepted_forms(self):
        for value, expected in {
            "@some.user_1": ("some.user_1", None),
            "some.user_1": ("some.user_1", None),
            "https://www.tiktok.com/@some.user?lang=en": ("some.user", None),
            "https://www.tiktok.com/@some.user/video/7123456789012345678?x=1": ("some.user", "7123456789012345678"),
        }.items():
            with self.subTest(value):
                self.assertEqual(parse_target(value), expected)

    def test_other_urls_are_refused(self):
        for value in ("https://vm.tiktok.com/ZM123/", "https://example.com/a", ""):
            with self.subTest(value), self.assertRaises(ValueError):
                parse_target(value)


class ListChannelVideosTests(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def run_with(self, stdout="", returncode=0, max_videos=None):
        done = subprocess.CompletedProcess([], returncode, stdout, "")
        with mock.patch("subprocess.run", return_value=done) as run:
            return list_channel_videos("user", max_videos), run.call_args.args[0]

    def test_keeps_only_video_ids(self):
        ids, _ = self.run_with("111\n\nWARNING: x\n222\n")
        self.assertEqual(ids, ["111", "222"])

    def test_max_videos_is_passed_to_ytdlp(self):
        _, cmd = self.run_with("111\n", max_videos=5)
        self.assertEqual(cmd[cmd.index("--playlist-end") + 1], "5")

    def test_errors_give_no_videos(self):
        self.assertEqual(self.run_with(returncode=1)[0], [])
        with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("yt-dlp", 1)):
            self.assertEqual(list_channel_videos("user"), [])


if __name__ == "__main__":
    unittest.main()
