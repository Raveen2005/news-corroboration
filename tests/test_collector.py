"""Step 6: a full collection run, with fake network and in-memory database."""

from pathlib import Path

from newscorr.collector import run_once
from newscorr.config import Config, Outlet, Settings
from newscorr.fetch import Response
from newscorr.storage import Storage

FIXTURES = Path(__file__).parent / "fixtures"
FEED_URL = "https://example.com/rss"


class FakeFetcher:
    def __init__(self, pages, blocked=()):
        self.pages, self.blocked, self.calls = pages, set(blocked), []

    def get(self, url, headers=None):
        self.calls.append((url, headers or {}))
        if url in self.blocked:
            return None
        status, text, hdrs = self.pages.get(url, (404, "", {}))
        return Response(url=url, status=status, text=text, headers=hdrs)


def make_config():
    return Config(
        settings=Settings(user_agent="TestBot/1.0"),
        outlets=[Outlet(id="example", name="Example", country="lk", feeds=[FEED_URL])],
    )


def pages():
    return {
        FEED_URL: (200, (FIXTURES / "sample_feed.xml").read_text(), {"ETag": '"v1"'}),
        "https://example.com/news/floods": (200, (FIXTURES / "sample_article.html").read_text(), {}),
        "https://example.com/business/rates": (200, (FIXTURES / "sample_article.html").read_text(), {}),
    }


def test_first_run_stores_new_articles():
    storage = Storage(":memory:")
    summary = run_once(make_config(), FakeFetcher(pages()), storage)
    assert summary.new_articles == 2
    row = storage.conn.execute(
        "SELECT * FROM articles WHERE url = 'https://example.com/news/floods'").fetchone()
    assert row["status"] == "ok"
    assert row["wire_hint"] == "AFP"
    assert "12,000" in row["body"]


def test_second_run_adds_nothing_and_sends_etag():
    storage = Storage(":memory:")
    run_once(make_config(), FakeFetcher(pages()), storage)
    fetcher = FakeFetcher(pages())
    summary = run_once(make_config(), fetcher, storage)
    assert summary.new_articles == 0
    feed_headers = [h for url, h in fetcher.calls if url == FEED_URL][0]
    assert feed_headers.get("If-None-Match") == '"v1"'


def test_blocked_article_keeps_title_without_body():
    storage = Storage(":memory:")
    run_once(make_config(), FakeFetcher(pages(), blocked={"https://example.com/news/floods"}), storage)
    row = storage.conn.execute(
        "SELECT status, body FROM articles WHERE url = 'https://example.com/news/floods'").fetchone()
    assert row["status"] == "blocked" and row["body"] is None


def test_broken_feed_does_not_crash_run():
    storage = Storage(":memory:")
    summary = run_once(make_config(), FakeFetcher({FEED_URL: (500, "", {})}), storage)
    assert summary.errors == 1 and summary.new_articles == 0
