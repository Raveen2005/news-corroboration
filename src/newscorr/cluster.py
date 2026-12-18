"""STEP 8: Group articles from different outlets that report the same event.

Tests that check this file:  pytest tests/test_cluster.py

This turns notebooks/01_embeddings.ipynb into real, tested code. The pipeline:

    load_recent_articles  ->  text_for_embedding  ->  embed  ->  cluster_embeddings
        ->  group_clusters  ->  save_events

run_clustering() at the bottom chains them together and is given to you.
Start with text_for_embedding (the easiest, no database needed), then do the
rest top to bottom. Each one has its own tests.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

import numpy as np

from .storage import Storage, utcnow

log = logging.getLogger(__name__)

DEFAULT_MODEL = "all-MiniLM-L6-v2"
DEFAULT_HOURS = 48          # only cluster news from the last 2 days
DEFAULT_THRESHOLD = 0.4     # max cosine distance inside a cluster (0 = identical)
BODY_CHARS = 300            # how much of the body to add to the title


@dataclass
class Article:
    id: int
    outlet_id: str
    title: str
    body: str | None
    published_at: str | None


class Embedder(Protocol):
    """Anything with this encode() works. Tests pass in a tiny fake one, so they
    never download a model (same trick as FakeFetcher in test_collector.py)."""

    def encode(self, texts: list[str]) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    """Given to you: the real embedder, the same model you used in the notebook.

    The import is inside __init__ so that importing this file (and running the
    tests) stays fast and does not need the model.
    """

    def __init__(self, model_name: str = DEFAULT_MODEL):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)

    def encode(self, texts: list[str]) -> np.ndarray:
        return self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False)


# ---- 1. load ------------------------------------------------------------------
def load_recent_articles(storage: Storage, hours: int = DEFAULT_HOURS,
                         now: datetime | None = None) -> list[Article]:
    """Articles published in the last `hours` hours, oldest id first.

    Why a time window: the same words ("floods", "election") come back every
    month. Two stories a week apart are almost never the same event.

    TODO:
      - If now is None, use datetime.now(timezone.utc). (Tests pass a fixed `now`
        so the result does not depend on when you run them.)
      - cutoff = (now - timedelta(hours=hours)).isoformat(timespec="seconds")
      - SELECT id, outlet_id, title, body, published_at FROM articles
        WHERE COALESCE(published_at, fetched_at) >= ?   ORDER BY id
        COALESCE picks the first non-NULL value, so an article with no
        published date falls back to when we fetched it.
        (Comparing ISO strings works because they sort like the dates they are.)
      - Turn each row into an Article(...) and return the list.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(hours=hours)).isoformat(timespec="seconds")
    rows = storage.conn.execute(
        """SELECT id, outlet_id, title, body, published_at FROM articles
           WHERE COALESCE(published_at, fetched_at) >= ?
           ORDER BY id""",
        (cutoff,),
    ).fetchall()
    return [Article(r["id"], r["outlet_id"], r["title"], r["body"], r["published_at"])
            for r in rows]


# ---- 2. text ------------------------------------------------------------------
def text_for_embedding(title: str, body: str | None, body_chars: int = BODY_CHARS) -> str:
    """The text we turn into a vector: the title plus the start of the body.

    Why: in the notebook, long or vague headlines (live blogs!) fell out of their
    cluster. The first few sentences of a story usually say who, what and where.

    TODO:
      - Strip the title.
      - If there is no body (None or ""), return just the title.
      - Otherwise collapse whitespace in the body (" ".join(body.split())),
        keep the first body_chars characters, and return f"{title}. {start}".
    """
    title = title.strip()
    if not body:
        return title
    start = " ".join(body.split())[:body_chars]   # tidy spaces, keep the opening
    return f"{title}. {start}"


# ---- 3. embed -----------------------------------------------------------------
def embed(articles: list[Article], embedder: Embedder) -> np.ndarray:
    """One vector per article, in the same order.

    TODO: build a list of text_for_embedding(a.title, a.body) for every article,
    call embedder.encode(texts) once (one big batch is much faster than one at
    a time), and return np.asarray(...) of the result.
    """
    texts = [text_for_embedding(a.title, a.body) for a in articles]
    return np.asarray(embedder.encode(texts))    # one batch for all articles


# ---- 4. cluster ---------------------------------------------------------------
def cluster_embeddings(embeddings: np.ndarray, threshold: float = DEFAULT_THRESHOLD) -> list[int]:
    """A cluster label for each vector. Same label = same event.

    TODO:
      - 0 vectors -> return [].  1 vector -> return [0].
        (AgglomerativeClustering needs at least 2 rows.)
      - Otherwise, exactly as in your notebook:
            from sklearn.cluster import AgglomerativeClustering
            model = AgglomerativeClustering(n_clusters=None, metric="cosine",
                                            linkage="average",
                                            distance_threshold=threshold)
        and return model.fit_predict(embeddings).tolist()
    (Importing sklearn inside the function keeps `python -m newscorr collect`
    fast, because the collector never needs it.)
    """
    n = len(embeddings)
    if n == 0:
        return []
    if n == 1:
        return [0]
    from sklearn.cluster import AgglomerativeClustering

    model = AgglomerativeClustering(
        n_clusters=None, metric="cosine", linkage="average", distance_threshold=threshold,
    )
    return model.fit_predict(embeddings).tolist()


# ---- 5. group -----------------------------------------------------------------
def group_clusters(articles: list[Article], labels: list[int],
                   min_outlets: int = 2) -> list[list[Article]]:
    """Turn labels into groups of articles, keeping only corroborated events.

    TODO:
      - Make a dict {label: [articles with that label]}. zip(articles, labels)
        walks both lists together; dict.setdefault(label, []).append(a) is handy.
      - Keep only groups with at least min_outlets DIFFERENT outlets.
        len({a.outlet_id for a in group}) counts them (a set drops repeats).
        Why: one outlet posting two similar stories is not corroboration.
      - Sort the kept groups biggest first (sort(key=len, reverse=True)) and return them.
    """
    groups: dict[int, list[Article]] = {}
    for article, label in zip(articles, labels):
        groups.setdefault(label, []).append(article)
    kept = [g for g in groups.values() if len({a.outlet_id for a in g}) >= min_outlets]
    kept.sort(key=len, reverse=True)             # biggest events first
    return kept


# ---- 6. save ------------------------------------------------------------------
def save_events(storage: Storage, groups: list[list[Article]]) -> int:
    """Write the groups to the events and article_events tables. Return how many.

    For now each run starts fresh: we delete the old events and write the new
    ones. (Keeping event ids stable across runs is a later improvement.)

    TODO:
      - DELETE FROM article_events, then DELETE FROM events (links first, since
        they point at events).
      - created = utcnow()  (once, so every event from this run shares it)
      - For each group:
          * INSERT INTO events (created_at, headline, first_published, n_articles, n_outlets)
            headline = group[0].title
            first_published = min of the published_at values that are not None,
                              or None if there are none
            n_articles = len(group); n_outlets = number of distinct outlet_ids
          * event_id = cursor.lastrowid
          * INSERT INTO article_events (event_id, article_id) for every article.
            conn.executemany(sql, list_of_tuples) does many rows in one call.
      - storage.conn.commit() so it is really saved, then return len(groups).
    """
    conn = storage.conn
    conn.execute("DELETE FROM article_events")   # links first, they point at events
    conn.execute("DELETE FROM events")
    created = utcnow()
    for group in groups:
        dates = [a.published_at for a in group if a.published_at]
        cur = conn.execute(
            """INSERT INTO events (created_at, headline, first_published, n_articles, n_outlets)
               VALUES (?, ?, ?, ?, ?)""",
            (created, group[0].title, min(dates) if dates else None,
             len(group), len({a.outlet_id for a in group})),
        )
        conn.executemany(
            "INSERT INTO article_events (event_id, article_id) VALUES (?, ?)",
            [(cur.lastrowid, a.id) for a in group],
        )
    conn.commit()
    return len(groups)


# ---- all together (given) -------------------------------------------------------
def run_clustering(storage: Storage, embedder: Embedder, hours: int = DEFAULT_HOURS,
                   threshold: float = DEFAULT_THRESHOLD, min_outlets: int = 2,
                   now: datetime | None = None) -> list[list[Article]]:
    articles = load_recent_articles(storage, hours=hours, now=now)
    log.info("Clustering %d articles from the last %d hours", len(articles), hours)
    if not articles:
        save_events(storage, [])
        return []
    labels = cluster_embeddings(embed(articles, embedder), threshold=threshold)
    groups = group_clusters(articles, labels, min_outlets=min_outlets)
    save_events(storage, groups)
    log.info("Found %d events covered by %d+ outlets", len(groups), min_outlets)
    return groups