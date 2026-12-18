"""STEP 6: One collection run: poll every enabled feed, store any new articles.

Tests that check this file:  pytest tests/test_collector.py

This is where steps 2-5 come together. run_once() is given to you;
your job is collect_feed().
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol

import requests

from .config import Config, Outlet
from .extract import detect_wire, extract_text
from .feeds import parse_feed
from .fetch import Response
from .storage import Storage

log = logging.getLogger(__name__)


class Fetcher(Protocol):
    """Anything with this get() method works here. That is how the tests swap in
    a fake fetcher with no internet (look at FakeFetcher in tests/test_collector.py)."""

    def get(self, url: str, headers: dict[str, str] | None = None) -> Response | None: ...


@dataclass
class RunSummary:
    new_articles: int = 0
    errors: int = 0
    per_outlet: dict[str, int] = field(default_factory=dict)


def collect_feed(outlet: Outlet, feed_url: str, fetcher: Fetcher, storage: Storage,
                 max_new: int, summary: RunSummary) -> None:
    """Poll one feed and store its new articles. Update `summary` as you go.

    TODO, in this order:

    A. Conditional GET (saves bandwidth for us and the site):
       state = storage.get_feed_state(feed_url). If it has an etag, send header
       "If-None-Match": etag. If it has last_modified, send "If-Modified-Since".

    B. resp = fetcher.get(feed_url, headers=headers)
       - None        -> robots.txt blocked the feed: log a warning and return.
       - otherwise   -> storage.save_feed_state(feed_url, resp.headers.get("ETag"),
                        resp.headers.get("Last-Modified"), resp.status)
       - status 304  -> nothing new, return.
       - status >=400-> log an error, summary.errors += 1, return.

    C. items = parse_feed(resp.text). Keep only items whose url is not stored yet,
       and at most max_new of them.

    D. For each new item:
       - page = fetcher.get(item.url), inside try/except requests.RequestException.
         On an exception: log, summary.errors += 1, `continue` (not stored, so the
         next run retries it).
       - page is None        -> status "blocked", body None (we keep title + summary).
       - page.status >= 400  -> log, summary.errors += 1, continue.
       - otherwise           -> body = extract_text(page.text, url=item.url);
                                status "ok" if body else "no_text".
       - storage.add_article(..., wire_hint=detect_wire(body or item.summary), ...)
       - If it returned True: summary.new_articles += 1 and add 1 to
         summary.per_outlet[outlet.id].
    """
    # A. Ask "anything new since last time?" using what we saved last run.
    headers: dict[str, str] = {}
    state = storage.get_feed_state(feed_url)
    if state is not None:
        if state["etag"]:
            headers["If-None-Match"] = state["etag"]
        if state["last_modified"]:
            headers["If-Modified-Since"] = state["last_modified"]

    # B. Download the feed and decide whether to carry on.
    resp = fetcher.get(feed_url, headers=headers)
    if resp is None:
        log.warning("[%s] robots.txt blocks feed %s", outlet.id, feed_url)
        return
    storage.save_feed_state(feed_url, resp.headers.get("ETag"),
                            resp.headers.get("Last-Modified"), resp.status)
    if resp.status == 304:
        log.info("[%s] no changes in %s", outlet.id, feed_url)
        return
    if resp.status >= 400:
        log.error("[%s] feed %s returned HTTP %s", outlet.id, feed_url, resp.status)
        summary.errors += 1
        return

    # C. Keep only articles we haven't stored yet, at most max_new of them.
    items = parse_feed(resp.text)
    new_items = [item for item in items if not storage.has_url(item.url)][:max_new]

    # D. Download, extract and save each new article.
    for item in new_items:
        try:
            page = fetcher.get(item.url)
        except requests.RequestException as e:
            log.warning("[%s] could not download %s: %s", outlet.id, item.url, e)
            summary.errors += 1
            continue                                  # not stored, so next run retries it

        if page is None:
            status, body = "blocked", None            # robots.txt said no; keep title + summary
        elif page.status >= 400:
            log.warning("[%s] %s returned HTTP %s", outlet.id, item.url, page.status)
            summary.errors += 1
            continue
        else:
            body = extract_text(page.text, url=item.url)
            status = "ok" if body else "no_text"

        added = storage.add_article(
            outlet_id=outlet.id,
            url=item.url,
            title=item.title,
            feed_summary=item.summary,
            body=body,
            published_at=item.published_at,
            wire_hint=detect_wire(body or item.summary),
            status=status,
        )
        if added:
            summary.new_articles += 1
            summary.per_outlet[outlet.id] = summary.per_outlet.get(outlet.id, 0) + 1


def run_once(config: Config, fetcher: Fetcher, storage: Storage) -> RunSummary:
    summary = RunSummary()
    run_id = storage.start_run()
    for outlet in config.enabled_outlets:
        for feed_url in outlet.feeds:
            try:
                collect_feed(outlet, feed_url, fetcher, storage,
                             config.settings.max_new_articles_per_feed, summary)
            except NotImplementedError:
                raise  # let unfinished TODOs show up loudly
            except Exception:  # one broken feed must not stop the whole run
                log.exception("[%s] unexpected error on %s", outlet.id, feed_url)
                summary.errors += 1
    storage.finish_run(run_id, summary.new_articles, summary.errors)
    return summary
