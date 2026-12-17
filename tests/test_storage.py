"""Step 3: saving articles in SQLite."""

import pytest

from newscorr.storage import Storage


@pytest.fixture
def storage():
    s = Storage(":memory:")  # a throwaway database that lives in RAM
    yield s
    s.close()


def add(storage, url="https://example.com/a", body="Some text"):
    return storage.add_article(
        outlet_id="example", url=url, title="Title", feed_summary="teaser",
        body=body, published_at=None, wire_hint=None, status="ok",
    )


def test_add_article_then_has_url(storage):
    assert not storage.has_url("https://example.com/a")
    assert add(storage) is True
    assert storage.has_url("https://example.com/a")


def test_same_url_is_not_stored_twice(storage):
    assert add(storage) is True
    assert add(storage) is False
    assert storage.count_by_outlet()[0]["n"] == 1


def test_identical_bodies_get_identical_hash(storage):
    add(storage, url="https://a.com/1", body="Same   words here")
    add(storage, url="https://b.com/2", body="Same words here")
    hashes = {r[0] for r in storage.conn.execute("SELECT content_hash FROM articles")}
    assert len(hashes) == 1


def test_feed_state_round_trip(storage):
    storage.save_feed_state("https://example.com/rss", '"abc"', None, 200)
    storage.save_feed_state("https://example.com/rss", None, None, 304)
    row = storage.get_feed_state("https://example.com/rss")
    assert row["etag"] == '"abc"'  # a 304 reply must not wipe the saved ETag
    assert row["last_status"] == 304
