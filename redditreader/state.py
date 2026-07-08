"""Per-subreddit state tracking and the "what's new since last run" diff logic."""

import json
import os
import time
from datetime import datetime, timezone


def load_state(path):
    if not os.path.exists(path):
        return {"subreddits": {}}
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    state.setdefault("subreddits", {})
    return state


def save_state(state, path):
    """Atomic write: temp file in the same directory, then os.replace()."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
        f.write("\n")
    os.replace(tmp_path, path)


def first_run_cutoff(backfill_hours=None, now=None):
    """created_utc cutoff for a subreddit with no state: UTC midnight of today,
    or now - backfill_hours if a wider window was requested."""
    if now is None:
        now = time.time()
    if backfill_hours is not None:
        return now - backfill_hours * 3600
    dt = datetime.fromtimestamp(now, tz=timezone.utc)
    midnight = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.timestamp()


def make_stop_check(last_fullname, last_created_utc, first_run_cutoff_utc):
    """Build the stop_when(item) predicate for walking a listing newest->oldest.

    Incremental runs stop at the stored fullname (primary) or at a created_utc
    at/before the stored timestamp (fallback if the stored item was deleted).
    First runs (no stored fullname) stop once items predate the cutoff window.
    """
    if last_fullname is not None:
        def stop_when(item):
            if item.get("name") == last_fullname:
                return True
            created = item.get("created_utc")
            return created is not None and last_created_utc is not None and created <= last_created_utc
    else:
        def stop_when(item):
            created = item.get("created_utc")
            return created is None or created < first_run_cutoff_utc
    return stop_when


def get_sub_state(state, subreddit):
    return state["subreddits"].get(subreddit, {})


def advance_sub_state(state, subreddit, newest_post, newest_comment):
    """Advance state to the newest post/comment seen this run (either may be None)."""
    entry = state["subreddits"].setdefault(subreddit, {})
    if newest_post is not None:
        entry["last_post_fullname"] = newest_post.get("name")
        entry["last_post_created_utc"] = newest_post.get("created_utc")
    if newest_comment is not None:
        entry["last_comment_fullname"] = newest_comment.get("name")
        entry["last_comment_created_utc"] = newest_comment.get("created_utc")
