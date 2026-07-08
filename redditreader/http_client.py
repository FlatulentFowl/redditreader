"""Shared rate-limited HTTP client for Reddit's public JSON endpoints.

Every request the tool makes (post listings, comment listings, backfill
lookups) must go through one RedditHTTPClient instance so the delay gate
and retry/backoff apply globally.
"""

import logging
import time

import requests

logger = logging.getLogger(__name__)

MAX_RETRIES_429 = 5
MAX_RETRIES_5XX = 3
BACKOFF_BASE_SECONDS = 2.0
BACKOFF_CAP_SECONDS = 60.0
REQUEST_TIMEOUT_SECONDS = 30.0


class RedditHTTPError(Exception):
    """Raised when a request ultimately fails after retries."""


class RedditHTTPClient:
    def __init__(self, user_agent, request_delay_seconds=1.5):
        self._session = requests.Session()
        self._session.headers["User-Agent"] = user_agent
        self._delay = request_delay_seconds
        self._last_request_at = 0.0

    def _wait_for_gate(self):
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self._delay:
            time.sleep(self._delay - elapsed)

    def get_json(self, url, params=None):
        """GET a Reddit .json URL, honoring the rate gate and retrying on 429/5xx."""
        retries_429 = 0
        retries_5xx = 0
        while True:
            self._wait_for_gate()
            try:
                response = self._session.get(
                    url, params=params, timeout=REQUEST_TIMEOUT_SECONDS
                )
            except requests.RequestException as exc:
                raise RedditHTTPError(f"request to {url} failed: {exc}") from exc
            finally:
                self._last_request_at = time.monotonic()

            if response.status_code == 429:
                retries_429 += 1
                if retries_429 > MAX_RETRIES_429:
                    raise RedditHTTPError(f"rate limited on {url} after {MAX_RETRIES_429} retries")
                delay = self._retry_delay(response, retries_429)
                logger.warning("429 from %s; retry %d/%d in %.1fs", url, retries_429, MAX_RETRIES_429, delay)
                time.sleep(delay)
                continue

            if response.status_code >= 500:
                retries_5xx += 1
                if retries_5xx > MAX_RETRIES_5XX:
                    raise RedditHTTPError(
                        f"HTTP {response.status_code} from {url} after {MAX_RETRIES_5XX} retries"
                    )
                delay = self._retry_delay(response, retries_5xx)
                logger.warning(
                    "HTTP %d from %s; retry %d/%d in %.1fs",
                    response.status_code, url, retries_5xx, MAX_RETRIES_5XX, delay,
                )
                time.sleep(delay)
                continue

            if response.status_code != 200:
                raise RedditHTTPError(f"HTTP {response.status_code} from {url}")

            try:
                return response.json()
            except ValueError as exc:
                raise RedditHTTPError(f"malformed JSON from {url}: {exc}") from exc

    @staticmethod
    def _retry_delay(response, attempt):
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return min(float(retry_after), BACKOFF_CAP_SECONDS)
            except ValueError:
                pass
        return min(BACKOFF_BASE_SECONDS * (2 ** (attempt - 1)), BACKOFF_CAP_SECONDS)
