"""Full-content stdout formatting and dated JSON persistence."""

import json
import os
from datetime import datetime, timezone

BASE_URL = "https://www.reddit.com"


def _absolute(link):
    """link_permalink is sometimes absolute, permalink always relative — normalize."""
    if not link:
        return None
    return link if link.startswith("http") else BASE_URL + link


def _utc(ts):
    if ts is None:
        return "unknown time"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def post_record(post):
    """Normalize a raw post dict to the fields we report and store."""
    is_self = post.get("is_self", False)
    return {
        "kind": "post",
        "fullname": post.get("name"),
        "id": post.get("id"),
        "title": post.get("title"),
        "author": post.get("author"),
        "selftext": post.get("selftext") if is_self else None,
        "url": None if is_self else post.get("url"),
        "permalink": BASE_URL + post.get("permalink", ""),
        "score": post.get("score"),
        "created_utc": post.get("created_utc"),
    }


def comment_record(comment, parent_post=None):
    """Normalize a raw comment dict; parent_post (normalized record) gives post context."""
    return {
        "kind": "comment",
        "fullname": comment.get("name"),
        "id": comment.get("id"),
        "author": comment.get("author"),
        "body": comment.get("body"),
        "permalink": BASE_URL + comment.get("permalink", ""),
        "link_id": comment.get("link_id"),
        "post_title": parent_post.get("title") if parent_post else comment.get("link_title"),
        "post_permalink": (
            parent_post.get("permalink") if parent_post
            else _absolute(comment.get("link_permalink"))
        ),
        "score": comment.get("score"),
        "created_utc": comment.get("created_utc"),
    }


def print_subreddit_report(subreddit, posts, comments, backfilled_posts):
    """Print full content of everything new in one subreddit, readable in a cron log."""
    print(f"\n{'=' * 70}")
    print(f"r/{subreddit}: {len(posts)} new post(s), {len(comments)} new comment(s)")
    print("=" * 70)

    for post in posts:
        _print_post(post, label="NEW POST")
    for post in backfilled_posts:
        _print_post(post, label="PARENT POST (backfilled, not new)")
    for comment in comments:
        print(f"\n--- NEW COMMENT by u/{comment['author']} "
              f"({_utc(comment['created_utc'])}, score {comment['score']}) ---")
        print(f"On post: {comment['post_title'] or comment['link_id']}")
        if comment["post_permalink"]:
            print(f"Post link: {comment['post_permalink']}")
        print(f"Comment link: {comment['permalink']}")
        print()
        print(comment["body"] or "(no body)")


def _print_post(post, label):
    print(f"\n--- {label}: {post['title']} ---")
    print(f"By u/{post['author']} at {_utc(post['created_utc'])}, score {post['score']}")
    print(f"Link: {post['permalink']}")
    if post["selftext"]:
        print()
        print(post["selftext"])
    elif post["url"]:
        print(f"URL: {post['url']}")


def write_output(output_dir, subreddit, posts, comments, backfilled_posts, run_ts=None):
    """Append this run's records to output/<subreddit>/<YYYY-MM-DD>.json."""
    if run_ts is None:
        run_ts = datetime.now(tz=timezone.utc)
    date_str = run_ts.strftime("%Y-%m-%d")
    directory = os.path.join(output_dir, subreddit)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, f"{date_str}.json")

    runs = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            runs = json.load(f)
        if not isinstance(runs, list):
            runs = [runs]

    runs.append({
        "run_at_utc": run_ts.strftime("%Y-%m-%d %H:%M:%S"),
        "posts": posts,
        "comments": comments,
        "backfilled_parent_posts": backfilled_posts,
    })
    with open(path, "w", encoding="utf-8") as f:
        json.dump(runs, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return path
