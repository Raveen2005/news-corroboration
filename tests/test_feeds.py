"""Step 2: reading RSS feeds."""

from pathlib import Path

from newscorr.feeds import normalize_url, parse_feed

FIXTURES = Path(__file__).parent / "fixtures"


def test_normalize_url_removes_tracking_and_fragment():
    url = "http://Example.com/a/story?utm_source=rss&id=7&fbclid=xyz#comments"
    assert normalize_url(url) == "https://example.com/a/story?id=7"


def test_normalize_url_keeps_plain_url():
    assert normalize_url("https://example.com/news/floods") == "https://example.com/news/floods"


def test_parse_feed_reads_items_and_skips_untitled():
    items = parse_feed((FIXTURES / "sample_feed.xml").read_text())
    assert [i.title for i in items] == ["Central bank holds rates steady", "Floods hit southern districts"]


def test_parse_feed_normalizes_links():
    items = parse_feed((FIXTURES / "sample_feed.xml").read_text())
    assert items[0].url == "https://example.com/business/rates"


def test_parse_feed_converts_dates_to_utc():
    items = parse_feed((FIXTURES / "sample_feed.xml").read_text())
    # 08:30 in Sri Lanka (+05:30) is 03:00 UTC
    assert items[0].published_at == "2026-12-16T03:00:00+00:00"
