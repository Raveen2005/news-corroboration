"""STEP 5: Polite HTTP fetching.

Tests that check this file:  pytest tests/test_fetch.py

"Polite" means three things here:
1. We identify ourselves with an honest User-Agent that links to the project.
2. We check robots.txt before downloading any page, and skip pages the
   site asks bots not to fetch.
3. We wait between requests to the same site, so we never hammer a server.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

log = logging.getLogger(__name__)


@dataclass
class Response:
    url: str
    status: int
    text: str
    headers: dict[str, str]


class PoliteFetcher:
    def __init__(self, user_agent: str, timeout: float = 20, per_host_delay: float = 3.0):
        self.user_agent = user_agent
        self.timeout = timeout
        self.per_host_delay = per_host_delay
        self.session = requests.Session()  # reuses connections, faster and kinder
        self.session.headers["User-Agent"] = user_agent
        self._robots: dict[str, RobotFileParser] = {}   # cache: one parser per site
        self._last_request_at: dict[str, float] = {}    # host -> time of last request

    # ---- robots.txt -------------------------------------------------------
    def allowed(self, url: str) -> bool:
        """True if robots.txt for this URL's site lets our user agent fetch it.

        TODO:
          1. base = "scheme://netloc" of the url (use urlsplit).
          2. If base is already in self._robots, use that parser (download robots.txt
             only once per site; a test checks this).
          3. Otherwise make parser = RobotFileParser() and fetch base + "/robots.txt"
             with self._raw_get(...):
               - status 401 or 403  -> parser.disallow_all = True
               - any other 4xx/5xx  -> parser.allow_all = True   (no file = no rules)
               - success            -> parser.parse(resp.text.splitlines())
               - requests.RequestException -> log a warning, parser.disallow_all = True
                 (when unsure, be cautious)
             Store it in self._robots[base].
          4. return parser.can_fetch(self.user_agent, url)
        """
        raise NotImplementedError("Step 5: write allowed")

    # ---- HTTP ---------------------------------------------------------------
    def _wait_for_host(self, url: str) -> None:
        """Sleep if we contacted this host less than per_host_delay seconds ago.

        TODO:
          - host = urlsplit(url).netloc
          - If there is a previous time for host, compute
            wait = self.per_host_delay - (time.monotonic() - last), and time.sleep(wait) if > 0.
          - Record time.monotonic() as the new last request time for host.
        (time.monotonic() is a clock that never jumps backwards, good for measuring gaps.)
        """
        raise NotImplementedError("Step 5: write _wait_for_host")

    def _raw_get(self, url: str, headers: dict[str, str] | None = None) -> Response:
        """Given to you: wait politely, then do the actual HTTP GET."""
        self._wait_for_host(url)
        r = self.session.get(url, timeout=self.timeout, headers=headers or {})
        return Response(url=r.url, status=r.status_code, text=r.text, headers=dict(r.headers))

    def get(self, url: str, headers: dict[str, str] | None = None) -> Response | None:
        """Fetch a page if robots.txt allows it. Return None when it is disallowed.

        TODO: if not self.allowed(url), log it and return None.
        Otherwise return self._raw_get(url, headers).
        """
        raise NotImplementedError("Step 5: write get")
