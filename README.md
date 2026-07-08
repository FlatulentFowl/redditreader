# redditreader

A small command-line tool, meant to run once daily (e.g. via cron), that checks one or more subreddits and reports what's new **since the last run**: new posts and new comments, with their full content. It uses Reddit's free public JSON endpoints (no OAuth, no API key) and tracks state between runs, so a late or skipped run never causes a gap.

## Setup

Requires Python 3.9+.

```sh
pip install -e .
cp config.example.json config.json
```

Edit `config.json`:

```json
{
  "subreddits": ["python", "learnpython"],
  "user_agent": "linux:redditreader:v1.0 (by /u/yourusername)",
  "output_dir": "output",
  "state_file": "state.json",
  "request_delay_seconds": 1.5
}
```

Set `user_agent` to something descriptive and unique that includes your Reddit username — Reddit throttles or blocks generic user agents on the public API.

## Usage

```sh
redditreader                 # or: python -m redditreader
redditreader --dry-run       # show what would be new without writing state/output
redditreader --config /path/to/config.json
redditreader --subreddits rust,golang          # one-off override of the config list
redditreader --limit 25                        # smaller listing pages (manual testing)
redditreader --first-run-backfill-hours 48     # widen the first-run window (default: today, UTC)
```

Every new post is printed in full (title, author, self text or link URL, permalink, score, time); every new comment likewise (author, full body, permalink, plus the post it belongs to). If a new comment belongs to an older post that isn't itself new, that parent post is fetched ("backfilled") and included so no comment appears without context.

The same records are appended to `output/<subreddit>/<YYYY-MM-DD>.json` for a durable, searchable history.

### How "new" works

`state.json` stores the newest post and comment seen per subreddit. Each run walks the listings newest→oldest and stops at the last-seen item, so "new" means "since the last run," not "in the last 24 hours."

On a subreddit's **first run** there is no last-seen item, so only items from the current UTC calendar day are collected (use `--first-run-backfill-hours N` for a wider window). Zero items on a quiet subreddit's first run is normal. State is still bootstrapped so the next run is a normal incremental diff.

If several configured subreddits are listed, a failure in one (bad name, network error) is logged and counted in the final `N/M succeeded` line, but the others still run and only successful subreddits have their state advanced. Exit code is 0 if all succeeded, 1 otherwise — useful for cron alerting.

## Cron

```cron
0 8 * * * cd /home/user/redditreader && /usr/bin/python3 -m redditreader >> logs/cron.log 2>&1
```

(Create the `logs/` directory first.)

## Rate limiting

All requests go through one shared session: spaced `request_delay_seconds` apart (default 1.5s), with a descriptive User-Agent, honoring `Retry-After` on HTTP 429 and falling back to exponential backoff (2s→4s→8s, capped) on 429/5xx.

## Known limitation

The comments feed (`/r/<sub>/comments.json`) only surfaces roughly the ~1000 most recent comments subreddit-wide, not full history. That's fine for low-to-medium-traffic subreddits, but on a very high-volume subreddit, comments can scroll off that window between daily runs and be silently missed.
