"""Command line entry point.

    python -m newscorr collect              # one run, then exit (for cron / Task Scheduler)
    python -m newscorr collect --loop       # keep running, every poll_interval_minutes
    python -m newscorr check-feeds          # test every feed URL in the config
    python -m newscorr stats                # what is in the database so far
    python -m newscorr cluster              # group recent articles into events (step 8)
    python -m newscorr copies               # count independent sources per event (step 9)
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


def cmd_cluster(args) -> None:
    # Imported here so `collect` never has to load the ML libraries.
    from .cluster import SentenceTransformerEmbedder, run_clustering

    cfg = load_config(args.config)
    storage = Storage(cfg.settings.database_path)
    groups = run_clustering(storage, SentenceTransformerEmbedder(), hours=args.hours,
                            threshold=args.threshold, min_outlets=args.min_outlets)
    if not groups:
        print("No events found. Collect more news, or try a higher --threshold.")
        return
    for i, group in enumerate(groups, 1):
        outlets = sorted({a.outlet_id for a in group})
        print(f"\nEvent {i}: {len(group)} articles from {len(outlets)} outlets ({', '.join(outlets)})")
        for a in group:
            print(f"   [{a.outlet_id}] {a.title}")


def cmd_copies(args) -> None:
    from .copies import run_copies

    cfg = load_config(args.config)
    storage = Storage(cfg.settings.database_path)
    results = run_copies(storage, threshold=args.threshold)
    if not results:
        print("No events yet. Run: python -m newscorr cluster")
        return
    headlines = dict(storage.conn.execute("SELECT id, headline FROM events").fetchall())
    for event_id, groups in results:
        outlets = {a.outlet_id for g in groups for a in g}
        print(f"\n{headlines[event_id]}")
        n = len(groups)
        print(f"   {len(outlets)} outlets, {n} independent source{'s' if n != 1 else ''}")
        for g in groups:
            names = sorted({a.outlet_id for a in g})
            note = "  (copies of one source)" if len(names) > 1 else ""
            print(f"     - {' + '.join(names)}{note}")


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
    p = sub.add_parser("cluster", help="group recent articles into events")
    p.add_argument("--hours", type=int, default=48, help="time window (default 48)")
    p.add_argument("--threshold", type=float, default=0.4,
                   help="max cosine distance inside an event (default 0.4)")
    p.add_argument("--min-outlets", type=int, default=2,
                   help="keep events reported by at least this many outlets (default 2)")
    p.set_defaults(func=cmd_cluster)
    p = sub.add_parser("copies", help="count independent sources in each event")
    p.add_argument("--threshold", type=float, default=0.6,
                   help="shingle Jaccard that counts as a copy (default 0.6)")
    p.set_defaults(func=cmd_copies)

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
    )
    args.func(args)


if __name__ == "__main__":
    main()
