"""Load config.json and merge CLI overrides."""

import json
import os

DEFAULTS = {
    "output_dir": "output",
    "state_file": "state.json",
    "request_delay_seconds": 1.5,
}


class ConfigError(Exception):
    pass


def load_config(path, subreddits_override=None):
    if not os.path.exists(path):
        raise ConfigError(
            f"config file not found: {path} (copy config.example.json to get started)"
        )
    try:
        with open(path, encoding="utf-8") as f:
            config = json.load(f)
    except ValueError as exc:
        raise ConfigError(f"invalid JSON in {path}: {exc}") from exc

    merged = dict(DEFAULTS)
    merged.update(config)

    if subreddits_override:
        merged["subreddits"] = subreddits_override

    subreddits = merged.get("subreddits")
    if not isinstance(subreddits, list) or not subreddits or not all(
        isinstance(s, str) and s.strip() for s in subreddits
    ):
        raise ConfigError("'subreddits' must be a non-empty list of subreddit names")
    merged["subreddits"] = [s.strip().lstrip("/").removeprefix("r/") for s in subreddits]

    user_agent = merged.get("user_agent")
    if not isinstance(user_agent, str) or not user_agent.strip():
        raise ConfigError(
            "'user_agent' must be a descriptive non-empty string, e.g. "
            "'linux:redditreader:v1.0 (by /u/yourusername)'"
        )

    delay = merged.get("request_delay_seconds")
    if not isinstance(delay, (int, float)) or delay < 0:
        raise ConfigError("'request_delay_seconds' must be a non-negative number")

    return merged
