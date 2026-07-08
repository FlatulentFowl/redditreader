# CLAUDE.md

## What this is

`redditreader` is a small standalone Python CLI, run once daily (typically via cron), that checks one or more configured subreddits and reports what's new **since the last run**: new posts and new comments, with their full content. It uses Reddit's free/public JSON endpoints (`.json` suffix, no OAuth), so it must respect Reddit's informal rate limits and User-Agent requirements for unauthenticated access.

This is a personal daily-use script — keep it simple, no over-engineering.

## Architecture

Single package `redditreader/`, one dependency (`requests`), packaged with a console entry point so it runs as `redditreader` or `python -m redditreader`.

| Module | Responsibility |
|---|---|
| `redditreader/http_client.py` | Shared `requests.Session` with the configured User-Agent, a rate-limit gate (~1.5s between requests), and retry/backoff (honor `Retry-After` on 429, else exponential 2s→4s→8s capped, ~5 retries; fewer retries on 5xx). **Every** HTTP request — posts, comments, backfill lookups — goes through this one gate. |
| `redditreader/reddit_api.py` | `fetch_new_posts()`, `fetch_new_comments()`, `fetch_post_by_id()`; pagination via `after=<fullname>` against `/r/<sub>/new.json` and `/r/<sub>/comments.json`, backfill via `/comments/<id>.json?limit=0`. |
| `redditreader/state.py` | Load/save `state.json` (atomic: write `state.json.tmp` then `os.replace()`), plus the "what's new" diff logic and the first-run today-only window. |
| `redditreader/config.py` | Load `config.json`, merge CLI overrides, validate. |
| `redditreader/output.py` | Full-content stdout formatting grouped by subreddit + dated JSON writer to `output/<subreddit>/<YYYY-MM-DD>.json` (append if run twice same day). |
| `redditreader/cli.py` | argparse entry point; per-subreddit try/except loop; per-run "already backfilled" set; `logging`-based errors; "N/M succeeded" summary; exit 0 if all succeeded else 1. |
| `redditreader/__main__.py` | Thin `python -m redditreader` shim. |

## Key behaviors (do not regress these)

- **"New" means since last run**, tracked in `state.json` per subreddit (`last_post_fullname`/`last_post_created_utc`, `last_comment_fullname`/`last_comment_created_utc`). Diff walks items newest→oldest, stopping at the stored fullname (primary) or a `created_utc` at/before the stored timestamp (fallback for deleted items). State only advances for subreddits that succeeded.
- **First run per subreddit**: no state entry → collect only items whose `created_utc` is on the current UTC calendar day (midnight → now); zero items is expected, not an error. State still bootstraps to the newest item seen so run two is a normal diff. `--first-run-backfill-hours N` widens this window.
- **Comment parent backfill**: a new comment on an old post triggers a fetch of that parent post so no comment is ever reported without its post context. Skip the fetch if the post was previously seen (state), captured in this run's post pass, or already backfilled this run (in-memory per-run set) — never fetch or store the same parent twice in one run.
- **Rate limiting is global**: backfill requests count too; nothing bypasses the shared session/gate.
- **`--dry-run`** fetches and prints what would be new without touching `state.json` or `output/`.
- **Atomic state writes** — never write `state.json` in place.
- **Output includes full content**, not counts: posts show title/author/selftext-or-url/permalink/score/created_utc; comments show author/body/permalink/parent post title+link/score/created_utc.

## Known limitation

`/r/<sub>/comments.json` only surfaces roughly the ~1000 most recent comments subreddit-wide. On very high-volume subreddits, comments can scroll off between daily runs and be silently missed. This is accepted by design (documented in README) — do not redesign around it.

## Config

`config.json` (default `./config.json`, override with `--config`); ship `config.example.json` and gitignore the real one plus `state.json`, `output/`, `logs/`:

```json
{
  "subreddits": ["python", "learnpython"],
  "user_agent": "linux:redditreader:v1.0 (by /u/yourusername)",
  "output_dir": "output",
  "state_file": "state.json",
  "request_delay_seconds": 1.5
}
```

`--subreddits sub1,sub2` overrides the config list for one-off runs.

## Development

- Install for development: `pip install -e .`
- Run: `redditreader --config config.json` or `python -m redditreader`
- Manual testing: always use `--dry-run` first (real runs permanently advance state); test against a real low-traffic subreddit with a small `--limit`.
- Verify incremental logic by running twice back-to-back (second run must report zero new items) and by manually rolling `state.json` back to an older fullname and re-running.
- Cron example: `0 8 * * * cd /home/user/redditreader && /usr/bin/python3 -m redditreader >> logs/cron.log 2>&1`
