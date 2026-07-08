"""Command-line entry point: per-subreddit loop, backfill, output, state advance."""

import argparse
import logging
import sys

from . import config as config_mod
from . import output as output_mod
from . import reddit_api, state as state_mod
from .http_client import RedditHTTPClient, RedditHTTPError

logger = logging.getLogger("redditreader")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="redditreader",
        description="Report new posts and comments in configured subreddits since the last run.",
    )
    parser.add_argument("--config", default="config.json", help="path to config.json (default: ./config.json)")
    parser.add_argument("--subreddits", help="comma-separated subreddits, overriding the config list")
    parser.add_argument("--dry-run", action="store_true",
                        help="fetch and print what would be new without writing state or output files")
    parser.add_argument("--limit", type=int, default=reddit_api.PAGE_LIMIT,
                        help="items per listing page (default 100; lower it for manual testing)")
    parser.add_argument("--first-run-backfill-hours", type=float, default=None, metavar="N",
                        help="on a subreddit's first run, collect the last N hours instead of just today (UTC)")
    return parser.parse_args(argv)


def process_subreddit(client, subreddit, state, output_dir, args, backfilled_this_run):
    """Fetch, diff, backfill, print, and persist one subreddit."""
    sub_state = state_mod.get_sub_state(state, subreddit)
    cutoff = state_mod.first_run_cutoff(args.first_run_backfill_hours)

    post_stop = state_mod.make_stop_check(
        sub_state.get("last_post_fullname"), sub_state.get("last_post_created_utc"), cutoff
    )
    new_posts_raw, newest_post_seen = reddit_api.fetch_new_posts(
        client, subreddit, post_stop, limit=args.limit
    )

    comment_stop = state_mod.make_stop_check(
        sub_state.get("last_comment_fullname"), sub_state.get("last_comment_created_utc"), cutoff
    )
    new_comments_raw, newest_comment_seen = reddit_api.fetch_new_comments(
        client, subreddit, comment_stop, limit=args.limit
    )

    posts = [output_mod.post_record(p) for p in new_posts_raw]
    posts_by_fullname = {p["fullname"]: p for p in posts}
    post_watermark_ts = sub_state.get("last_post_created_utc")

    backfilled = []
    comments = []
    for raw_comment in new_comments_raw:
        link_id = raw_comment.get("link_id")  # t3_<id> fullname of the parent post
        parent = posts_by_fullname.get(link_id) or backfilled_this_run.get(link_id)
        if parent is None and link_id and not _parent_previously_seen(raw_comment, post_watermark_ts):
            post_id = link_id.split("_", 1)[1]
            logger.info("backfilling parent post %s for a new comment in r/%s", link_id, subreddit)
            raw_parent = reddit_api.fetch_post_by_id(client, post_id)
            if raw_parent is not None:
                parent = output_mod.post_record(raw_parent)
                backfilled_this_run[link_id] = parent
                backfilled.append(parent)
        comments.append(output_mod.comment_record(raw_comment, parent))

    output_mod.print_subreddit_report(subreddit, posts, comments, backfilled)

    if args.dry_run:
        logger.info("dry run: skipping output file and state update for r/%s", subreddit)
        return

    if posts or comments:
        path = output_mod.write_output(output_dir, subreddit, posts, comments, backfilled)
        logger.info("wrote %s", path)

    is_first_run = not sub_state
    newest_post = new_posts_raw[0] if new_posts_raw else (newest_post_seen if is_first_run else None)
    newest_comment = new_comments_raw[0] if new_comments_raw else (
        newest_comment_seen if is_first_run else None
    )
    state_mod.advance_sub_state(state, subreddit, newest_post, newest_comment)


def _parent_previously_seen(raw_comment, post_watermark_ts):
    """Whether the comment's parent post was already captured by an earlier run's
    post pass — i.e. it predates the stored post watermark.

    Relies on link_created_utc from the comments listing; if the field is absent
    we assume not seen and backfill anyway (safe: at worst one extra request).
    """
    link_created = raw_comment.get("link_created_utc")
    return (
        post_watermark_ts is not None
        and link_created is not None
        and link_created <= post_watermark_ts
    )


def main(argv=None):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    args = parse_args(argv)

    subreddits_override = None
    if args.subreddits:
        subreddits_override = [s for s in args.subreddits.split(",") if s.strip()]

    try:
        config = config_mod.load_config(args.config, subreddits_override)
    except config_mod.ConfigError as exc:
        logger.error("%s", exc)
        return 2

    client = RedditHTTPClient(config["user_agent"], config["request_delay_seconds"])

    try:
        state = state_mod.load_state(config["state_file"])
    except ValueError as exc:
        logger.error("corrupted state file %s: %s", config["state_file"], exc)
        return 2

    backfilled_this_run = {}
    failed = []
    for subreddit in config["subreddits"]:
        try:
            process_subreddit(
                client, subreddit, state, config["output_dir"], args, backfilled_this_run
            )
        except (RedditHTTPError, ValueError, KeyError, OSError) as exc:
            logger.error("r/%s failed: %s", subreddit, exc)
            failed.append(subreddit)

    if not args.dry_run:
        state_mod.save_state(state, config["state_file"])

    total = len(config["subreddits"])
    print(f"\n{total - len(failed)}/{total} subreddit(s) succeeded"
          + (f" (failed: {', '.join(failed)})" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
