"""Step 8: clustering articles into events. No model is downloaded: a tiny fake
embedder turns each text into a vector based on which topic word it contains."""

from datetime import datetime, timezone

import numpy as np
import pytest

from newscorr.cluster import (
    Article,
    cluster_embeddings,
    embed,
    group_clusters,
    load_recent_articles,
    run_clustering,
    save_events,
    text_for_embedding,
)
from newscorr.storage import Storage

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
TOPICS = ["flood", "election", "cricket"]


class FakeEmbedder:
    """Text mentioning "flood" -> [1,0,0], "election" -> [0,1,0], and so on.
    Texts with no topic word get their own direction, so they match nothing."""

    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.append(list(texts))
        dims = len(TOPICS) + len(texts)
        rows = []
        for i, text in enumerate(texts):
            v = np.zeros(dims)
            hits = [j for j, t in enumerate(TOPICS) if t in text.lower()]
            v[hits[0] if hits else len(TOPICS) + i] = 1.0
            rows.append(v)
        return np.array(rows)


@pytest.fixture
def storage():
    s = Storage(":memory:")
    yield s
    s.close()


def add(storage, url, outlet, title, published_at, body="Some body text."):
    storage.add_article(outlet_id=outlet, url=url, title=title, feed_summary=None,
                        body=body, published_at=published_at, wire_hint=None, status="ok")


def art(id, outlet, title="t", published_at=None):
    return Article(id=id, outlet_id=outlet, title=title, body=None, published_at=published_at)


# ---- text_for_embedding --------------------------------------------------------
def test_text_is_title_plus_start_of_body():
    text = text_for_embedding("  Floods hit Colombo ", "Heavy   rain\nfell all night. " * 50, body_chars=19)
    assert text == "Floods hit Colombo. Heavy rain fell all"


def test_text_without_body_is_just_title():
    assert text_for_embedding("Floods hit Colombo", None) == "Floods hit Colombo"
    assert text_for_embedding("Floods hit Colombo", "") == "Floods hit Colombo"


# ---- load_recent_articles -------------------------------------------------------
def test_load_keeps_only_the_time_window(storage):
    add(storage, "https://a.lk/new", "a", "New", "2026-12-18T09:00:00+00:00")
    add(storage, "https://a.lk/old", "a", "Old", "2026-12-10T09:00:00+00:00")
    articles = load_recent_articles(storage, hours=48, now=NOW)
    assert [a.title for a in articles] == ["New"]
    assert isinstance(articles[0], Article) and articles[0].outlet_id == "a"


def test_load_falls_back_to_fetched_at_when_no_date(storage):
    add(storage, "https://a.lk/nodate", "a", "No date", None)  # fetched_at = right now
    articles = load_recent_articles(storage, hours=48)          # real "now"
    assert [a.title for a in articles] == ["No date"]


# ---- embed ------------------------------------------------------------------------
def test_embed_one_batch_one_row_per_article():
    fake = FakeEmbedder()
    articles = [art(1, "a", "Flood in Galle"), art(2, "b", "Election news")]
    vectors = embed(articles, fake)
    assert vectors.shape[0] == 2
    assert len(fake.calls) == 1          # one batch, not one call per article


# ---- cluster_embeddings -------------------------------------------------------------
def test_similar_vectors_share_a_label():
    v = np.array([[1, 0], [0.99, 0.05], [0, 1]], dtype=float)
    labels = cluster_embeddings(v, threshold=0.4)
    assert labels[0] == labels[1] != labels[2]


def test_cluster_handles_zero_and_one_article():
    assert cluster_embeddings(np.zeros((0, 3))) == []
    assert cluster_embeddings(np.array([[1.0, 0, 0]])) == [0]


# ---- group_clusters ------------------------------------------------------------------
def test_groups_need_two_different_outlets():
    articles = [art(1, "a"), art(2, "b"), art(3, "c"), art(4, "c"), art(5, "a")]
    labels = [0, 0, 1, 1, 2]
    groups = group_clusters(articles, labels, min_outlets=2)
    assert [[a.id for a in g] for g in groups] == [[1, 2]]   # label 1 is one outlet twice


def test_groups_sorted_biggest_first():
    articles = [art(1, "a"), art(2, "b"), art(3, "a"), art(4, "b"), art(5, "c")]
    groups = group_clusters(articles, [0, 0, 1, 1, 1], min_outlets=2)
    assert [len(g) for g in groups] == [3, 2]


# ---- save_events ----------------------------------------------------------------------
def test_save_events_writes_events_and_links(storage):
    group = [art(1, "a", "Floods", "2026-12-18T08:00:00+00:00"),
             art(2, "b", "Flooding", "2026-12-18T06:00:00+00:00"),
             art(3, "b", "More floods", None)]
    assert save_events(storage, [group]) == 1
    ev = storage.conn.execute("SELECT * FROM events").fetchone()
    assert ev["headline"] == "Floods"
    assert ev["first_published"] == "2026-12-18T06:00:00+00:00"
    assert (ev["n_articles"], ev["n_outlets"]) == (3, 2)
    links = storage.conn.execute("SELECT article_id FROM article_events WHERE event_id = ?",
                                 (ev["id"],)).fetchall()
    assert sorted(r["article_id"] for r in links) == [1, 2, 3]


def test_save_events_replaces_previous_run(storage):
    save_events(storage, [[art(1, "a"), art(2, "b")]])
    save_events(storage, [[art(3, "a"), art(4, "b")]])
    assert storage.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
    ids = [r[0] for r in storage.conn.execute("SELECT article_id FROM article_events")]
    assert sorted(ids) == [3, 4]


# ---- whole pipeline ---------------------------------------------------------------------
def test_run_clustering_end_to_end(storage):
    t = "2026-12-18T09:00:00+00:00"
    add(storage, "https://a.lk/1", "adaderana", "Flood kills 3 in Ratnapura", t)
    add(storage, "https://b.lk/1", "dailymirror", "Ratnapura flood death toll rises", t)
    add(storage, "https://c.com/1", "bbc", "Sri Lanka flood: three dead", t)
    add(storage, "https://a.lk/2", "adaderana", "Election date announced", t)
    add(storage, "https://a.lk/3", "adaderana", "Cricket: Sri Lanka win", t)
    add(storage, "https://old.lk/1", "island", "Flood last month", "2026-11-01T09:00:00+00:00")

    groups = run_clustering(storage, FakeEmbedder(), hours=48, now=NOW)

    assert len(groups) == 1                                      # only the flood story is corroborated
    assert {a.outlet_id for a in groups[0]} == {"adaderana", "dailymirror", "bbc"}
    assert storage.conn.execute("SELECT n_outlets FROM events").fetchone()[0] == 3
