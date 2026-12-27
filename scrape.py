#!/usr/bin/env python
"""Collect the comments of TikTok channels or videos.

    python scrape.py @channel --max-videos 20
    python scrape.py https://www.tiktok.com/@channel/video/1234567890123456789
    python scrape.py --file targets.txt
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from tiktok_comments.discover import parse_target
from tiktok_comments.scraper import scrape_channel, scrape_videos
from tiktok_comments.state import State


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def read_targets(path: Path) -> list[str]:
    lines = (line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="*", metavar="TARGET", help="@channel, channel URL or video URL")
    parser.add_argument("--file", type=Path, help="text file with one target per line")
    parser.add_argument("--max-videos", type=positive_int, help="only the N newest videos of each channel")
    parser.add_argument("--max-comments", type=positive_int, help="at most N top-level comments per video")
    parser.add_argument("--no-replies", action="store_true", help="skip replies (faster)")
    parser.add_argument("--workers", type=positive_int, default=4, help="videos scraped at once (default: 4)")
    parser.add_argument("--output", type=Path, default=Path("data"), help="output folder (default: data)")
    args = parser.parse_args()

    try:
        targets = [parse_target(t) for t in args.targets + (read_targets(args.file) if args.file else [])]
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if not targets:
        parser.error("give at least one TARGET, or --file")

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    state = State(args.output / "state.json")
    comments_dir = args.output / "comments"
    options = {
        "max_comments": args.max_comments,
        "include_replies": not args.no_replies,
        "workers": args.workers,
    }

    ok = True
    for username, video_id in targets:
        try:
            if video_id:
                result = scrape_videos([video_id], username, state, comments_dir, **options)
            else:
                result = scrape_channel(username, state, comments_dir, max_videos=args.max_videos, **options)
        except KeyboardInterrupt:
            print("\nInterrupted. Progress is saved; run the same command to continue.")
            return 130
        print(f"@{username}: {result['comments']} comments from {result['done']} video(s), "
              f"{result['failed']} failed, {result['truncated']} partial")
        ok = ok and not result["failed"] and result.get("videos_found") != 0
        if result["stopped_early"]:
            break
    print(f"Comments are in {comments_dir}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
