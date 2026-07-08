"""Fetchers for Reddit's public (unauthenticated) JSON endpoints.

Note: /r/<sub>/comments.json only surfaces roughly the ~1000 most recent
comments subreddit-wide; on very high-volume subreddits, comments can
scroll off that window between daily runs and be missed.
"""

BASE_URL = "https://www.reddit.com"
PAGE_LIMIT = 100
MAX_PAGES = 10  # safety cap on pagination per listing


def _fetch_listing(client, url, limit, stop_when):
    """Walk a Reddit listing newest->oldest, collecting items until stop_when(item)
    returns True or the listing is exhausted.

    Returns (collected, newest_seen): the collected raw item dicts, and the very
    first (newest) item in the listing even if it wasn't collected — needed to
    bootstrap state on a first run where nothing falls inside the window.
    """
    collected = []
    newest_seen = None
    after = None
    for _ in range(MAX_PAGES):
        params = {"limit": limit, "raw_json": 1}
        if after:
            params["after"] = after
        data = client.get_json(url, params=params)
        children = data.get("data", {}).get("children", [])
        if not children:
            return collected, newest_seen
        for child in children:
            item = child.get("data", {})
            if newest_seen is None:
                newest_seen = item
            if stop_when(item):
                return collected, newest_seen
            collected.append(item)
        after = data.get("data", {}).get("after")
        if not after:
            return collected, newest_seen
    return collected, newest_seen


def fetch_new_posts(client, subreddit, stop_when, limit=PAGE_LIMIT):
    """New posts in /r/<subreddit>, newest first, until stop_when(post) is True."""
    url = f"{BASE_URL}/r/{subreddit}/new.json"
    return _fetch_listing(client, url, limit, stop_when)


def fetch_new_comments(client, subreddit, stop_when, limit=PAGE_LIMIT):
    """Recent comments across /r/<subreddit>, newest first, until stop_when(comment) is True."""
    url = f"{BASE_URL}/r/{subreddit}/comments.json"
    return _fetch_listing(client, url, limit, stop_when)


def fetch_post_by_id(client, post_id):
    """Fetch a single post's full details (for backfilling a comment's parent).

    post_id is the bare id (no t3_ prefix). Returns the post data dict, or
    None if it can't be found in the response.
    """
    url = f"{BASE_URL}/comments/{post_id}.json"
    data = client.get_json(url, params={"limit": 0, "raw_json": 1})
    # Response is [post_listing, comment_listing]; the post is the first child.
    try:
        return data[0]["data"]["children"][0]["data"]
    except (KeyError, IndexError, TypeError):
        return None
