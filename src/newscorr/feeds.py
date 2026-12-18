"""STEP 2: Turn an RSS/Atom feed into a list of FeedItem records.

Tests that check this file:  pytest tests/test_feeds.py
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser

# Query parameters that only track where a click came from. Removing them
# lets us recognise the same article reached through different links.
TRACKING_PARAMS = {"fbclid", "gclid", "ref", "cmpid", "ito", "at_medium", "at_campaign"}


@dataclass(frozen=True)
class FeedItem:
    url: str
    title: str
    summary: str
    published_at: str | None  # ISO 8601 in UTC, or None if the feed gives no date


def normalize_url(url: str) -> str:
    """Canonical form of an article URL.

    "http://Example.com/a?utm_source=rss&id=7#top"  ->  "https://example.com/a?id=7"

    Why: the same story often arrives with different tracking junk on the end.
    If we don't clean URLs, we store duplicates.

    TODO:
      1. Split the URL into parts with urlsplit(url.strip()).
         Look at parts.scheme, parts.netloc, parts.path, parts.query.
      2. Turn parts.query into a list of (key, value) pairs with
         parse_qsl(parts.query, keep_blank_values=True), and keep only pairs whose
         key does NOT start with "utm_" and is NOT in TRACKING_PARAMS (compare lowercase).
      3. Use "https" when the scheme is http or https.
      4. Rebuild with urlunsplit((scheme, netloc.lower(), path or "/", urlencode(pairs), "")).
         The last "" drops the #fragment.
    """
        # 1. Split the URL into its parts
    parts = urlsplit(url.strip())

    # 2. Keep only the query pairs that aren't tracking junk
    pairs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]

    # 3. Force https (leave other schemes like ftp alone)
    scheme = "https" if parts.scheme in ("http", "https") else parts.scheme

    # 4. Rebuild it. Lowercase the domain, default the path to "/", and drop the #fragment
    return urlunsplit((scheme, parts.netloc.lower(), parts.path or "/", urlencode(pairs), ""))


def _to_iso(struct_time) -> str | None:
    """feedparser gives dates as UTC time.struct_time. Convert to an ISO string.

    Given to you, because time zones are fiddly:
    calendar.timegm reads a struct_time as UTC and returns a Unix timestamp.
    """
    if not struct_time:
        return None
    return datetime.fromtimestamp(calendar.timegm(struct_time), tz=timezone.utc).isoformat()


def parse_feed(content: str | bytes) -> list[FeedItem]:
    """Parse raw feed XML and return one FeedItem per usable entry.

    TODO:
      1. parsed = feedparser.parse(content). Entries are in parsed.entries,      
         and each entry works like a dict: entry.get("link"), entry.get("title"), ...
         Tip: try it in a Python shell on a real feed first and print an entry.
      2. Skip entries without a link or without a (stripped) title.
      3. Build a FeedItem:
           url          -> normalize_url(link)
           title        -> stripped title
           summary      -> entry.get("summary") or "" (stripped)
           published_at -> _to_iso(entry.get("published_parsed") or entry.get("updated_parsed"))
    """
    parsed = feedparser.parse(content)
    items = []
    for entry in parsed.entries:
        link = entry.get("link")
        title = (entry.get("title") or "").strip()
        if not link or not title:
            continue          # skip entries we can't use
        items.append(FeedItem(
            url=normalize_url(link),
            title=title,
            summary=(entry.get("summary") or "").strip(),
            published_at=_to_iso(entry.get("published_parsed") or entry.get("updated_parsed")),
        ))
    return items
