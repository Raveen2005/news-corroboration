"""Command line entry point.

    python -m newscorr collect              # one run, then exit (for cron / Task Scheduler)
    python -m newscorr collect --loop       # keep running, every poll_interval_minutes
    python -m newscorr check-feeds          # test every feed URL in the config
    python -m newscorr stats                # what is in the database so far
"""

from __future__ import annotations

import argparse
import logging
import time

from .collector import run_once
from .config import load_config
from .feeds import parse_feed
from .fetch import PoliteFetcher
from .storage import Storage


def make_fetcher(cfg) -> PoliteFetcher:
    s = cfg.settings
    return PoliteFetcher(s.user_agent, timeout=s.request_timeout_seconds, per_host_delay=s.per_host_delay_seconds)


def cmd_collect(args) -> None:
    cfg = load_config(args.config)
    storage = Storage(cfg.settings.database_path)
    fetcher = make_fetcher(cfg)
    while True:
        summary = run_once(cfg, fetcher, storage)
        logging.info("Run finished: %d new articles, %d errors %s",
                     summary.new_articles, summary.errors, summary.per_outlet)
        if not args.loop:
            break
        minutes = cfg.settings.poll_interval_minutes
        logging.info("Sleeping %d minutes (Ctrl+C to stop)", minutes)
        time.sleep(minutes * 60)


def cmd_check_feeds(args) -> None:
    cfg = load_config(args.config)
    fetcher = make_fetcher(cfg)
    for outlet in cfg.outlets:
        for url in outlet.feeds:
            try:
                resp = fetcher.get(url)
                if resp is None:
                    result = "SKIPPED (robots.txt disallows or unreachable)"
                elif resp.status >= 400:
                    result = f"HTTP {resp.status}"
                else:
                    n = len(parse_feed(resp.text))
                    result = f"OK, {n} items" if n else "fetched but 0 items (not a feed?)"
            except Exception as exc:
                result = f"ERROR {type(exc).__name__}: {exc}"
            flag = "" if outlet.enabled else " (disabled)"
            print(f"{outlet.id:<16}{flag} {result:<34} {url}")


def cmd_stats(args) -> None:
    cfg = load_config(args.config)
    storage = Storage(cfg.settings.database_path)
    rows = storage.count_by_outlet()
    if not rows:
        print("No articles yet. Run: python -m newscorr collect")
        return
    print(f"{'outlet':<16}{'articles':>9}{'with text':>11}  latest published")
    for r in rows:
        print(f"{r['outlet_id']:<16}{r['n']:>9}{r['with_text'] or 0:>11}  {r['latest'] or '-'}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="newscorr")
    parser.add_argument("--config", default="config/feeds.yaml")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("collect", help="poll feeds and store new articles")
    p.add_argument("--loop", action="store_true", help="repeat every poll_interval_minutes")
    p.set_defaults(func=cmd_collect)
    sub.add_parser("check-feeds", help="test every feed URL").set_defaults(func=cmd_check_feeds)
    sub.add_parser("stats", help="summarise the database").set_defaults(func=cmd_stats)

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
    )
    args.func(args)


if __name__ == "__main__":
    main()
