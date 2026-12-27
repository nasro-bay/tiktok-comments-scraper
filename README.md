# TikTok comment scraper

Collects the public comments and replies of TikTok channels or single videos and saves them as JSONL, for example to build a text dataset. No TikTok account, API key or browser is needed.

## Install

Python 3.10 or newer.

```bash
git clone https://github.com/nasro-bay/tiktok-comments-scraper.git
cd tiktok-comments-scraper
pip install -r requirements.txt
```

## Use

```bash
# the 20 newest videos of a channel
python scrape.py @channel --max-videos 20

# one video
python scrape.py https://www.tiktok.com/@channel/video/1234567890123456789

# many channels or videos, one per line (see targets.example.txt)
python scrape.py --file targets.txt
```

| Option | Meaning |
|---|---|
| `--max-videos N` | only the N newest videos of each channel |
| `--max-comments N` | at most N top-level comments per video |
| `--no-replies` | skip replies (faster) |
| `--workers N` | videos scraped at once (default 4) |
| `--output DIR` | output folder (default `data`) |

If a run is interrupted, run the same command again: finished videos are skipped and failed ones are retried. Comments posted after a video was finished are not picked up; use a new `--output` folder for a fresh copy.

## Output

One file per video, `data/comments/<video_id>.jsonl`, with one line per comment or reply:

```json
{"comment_id": "111", "text": "Nice video!", "video_id": "222", "channel": "channel", "is_reply": false, "parent_comment_id": null, "scrape_date": "2026-01-31"}
```

Commenters' names are not saved. Comments without text (stickers, images) are skipped. `data/state.json` keeps the progress and, for each video, the number of comments TikTok reports.

## Limits

- It uses TikTok's unofficial web endpoints, which can change or block you at any time. After 8 failed videos in a row the run stops; try again later, with fewer `--workers`.
- Without a login, TikTok often stops before the end, mostly on popular videos. These videos are shown as `partial` and marked `"truncated": true` in `data/state.json`. The text you get is real, but don't use the number of lines as the number of comments.
- If a channel's videos can't be listed, first upgrade yt-dlp: `pip install -U "yt-dlp[default]"`.

Follow TikTok's terms and your local law. Comments are written by real people: don't use them to identify or target anyone, and think about privacy before you share a dataset.

## Tests

```bash
python -m unittest discover
```

## Credits and license

The comment client is derived from [tiktok-comment-scrapper](https://github.com/romysaputrasihananda/tiktok-comment-scrapper) by romysaputrasihananda (MIT). Channel listing uses [yt-dlp](https://github.com/yt-dlp/yt-dlp).

[MIT](LICENSE)
