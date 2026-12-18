"""STEP 9: Copy detection. How many INDEPENDENT sources does each event have?

Tests that check this file:  pytest tests/test_copies.py

Step 8 found events like "UN climate fund pays out" with 4 outlets. But if Ada
Derana copied BBC word for word, and The Island copied Al Jazeera, that is 2
independent sources, not 4. Ten sites repeating one AFP story is still one source.

Inside each event we:
  1. decide which pairs of articles are copies       (shingles, jaccard, is_copy)
  2. join copies into groups, one group per source   (UnionFind, source_groups)
  3. save the count to events.independent_sources     (save_sources)

Run `python -m newscorr cluster` first (it makes the events), then
`python -m newscorr copies`.

Start with shingles, then go top to bottom. Each TODO has its own tests.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from .storage import Storage

log = logging.getLogger(__name__)

SHINGLE_SIZE = 5        # words per chunk
COPY_THRESHOLD = 0.6    # Jaccard at or above this = one text copied the other


@dataclass
class EventArticle:
    id: int
    outlet_id: str
    title: str
    body: str | None
    content_hash: str | None   # sha256 of the body, from step 3
    wire_hint: str | None      # "AFP", "Reuters"... from step 4


def words(text: str | None) -> list[str]:
    """Given to you: lowercase words, punctuation dropped. "Hello, World!" -> ["hello", "world"]"""
    if not text:
        return []
    return re.findall(r"\w+", text.lower())


# ---- 1. is it a copy? -------------------------------------------------------------
def shingles(text: str | None, k: int = SHINGLE_SIZE) -> set[str]:
    """All overlapping k-word chunks of the text, as a set of strings.

    "the cat sat on the mat" with k=3 ->
        {"the cat sat", "cat sat on", "sat on the", "on the mat"}

    Why: two articles that share many exact 5-word runs almost certainly share
    a source. Independent reporters describe the same facts in different words.

    TODO:
      - w = words(text). If w is empty, return an empty set().
      - If there are fewer than k words, return a set with all of them joined:
        {" ".join(w)}  (so short texts still get one shingle).
      - Otherwise return {" ".join(w[i:i + k]) for i in range(len(w) - k + 1)}
        (a "set comprehension": like a list comprehension, but with { }).
    """
    w = words(text)
    if not w:
        return set()
    if len(w) < k:
        return {" ".join(w)}
    return {" ".join(w[i:i + k]) for i in range(len(w) - k + 1)}


def jaccard(a: set, b: set) -> float:
    """How much two sets overlap, from 0.0 (nothing shared) to 1.0 (identical).

    jaccard = size of the intersection / size of the union.
    {1,2,3} and {2,3,4}: shared {2,3} = 2, together {1,2,3,4} = 4, so 0.5.

    TODO:
      - If both sets are empty, return 0.0 (avoid dividing by zero).
      - Otherwise return len(a & b) / len(a | b). (& is intersection, | is union.)
    """
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_copy(a: EventArticle, b: EventArticle, threshold: float = COPY_THRESHOLD) -> bool:
    """True if a and b should count as ONE source.

    TODO, check these in order and return True at the first one that matches:
      1. Exact copy: a.content_hash is not None and equals b.content_hash.
      2. Same wire: a.wire_hint is not None and equals b.wire_hint
         (two "(AFP)" stories are both AFP's reporting).
      3. Same headline: words(a.title) is not empty and equals words(b.title).
         (Ada Derana reused BBC's climate fund headline word for word.)
      4. Near copy: if both have a body, return
         jaccard(shingles(a.body), shingles(b.body)) >= threshold
    Otherwise return False.
    Why "is not None" matters: two articles that both have NO hash must not
    count as identical just because None == None.
    """
    if a.content_hash is not None and a.content_hash == b.content_hash:
        return True
    if a.wire_hint is not None and a.wire_hint == b.wire_hint:
        return True
    if words(a.title) and words(a.title) == words(b.title):
        return True
    if a.body and b.body:
        return jaccard(shingles(a.body), shingles(b.body)) >= threshold
    return False


# ---- 2. group the copies ------------------------------------------------------------
class UnionFind:
    """Keeps track of which items are in the same group, as you join them.

    Each item points at a "parent". Following parents up from any item ends at
    the group's root. Two items are in the same group if they reach the same root.
    Why not just a list of pairs: if A copied B and B copied C, then A, B and C
    are ONE source even though A and C were never compared directly. Union-find
    gets that right automatically.
    """

    def __init__(self, n: int):
        self.parent = list(range(n))   # at the start, everyone is their own root

    def find(self, x: int) -> int:
        """TODO: while self.parent[x] != x, move up: x = self.parent[x]. Return x."""
        while self.parent[x] != x:
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        """TODO: ra, rb = self.find(a), self.find(b). If they differ, join the
        groups by pointing one root at the other: self.parent[rb] = ra."""
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def source_groups(articles: list[EventArticle],
                  threshold: float = COPY_THRESHOLD) -> list[list[EventArticle]]:
    """Split one event's articles into groups; each group is one independent source.

    TODO:
      - uf = UnionFind(len(articles))
      - Compare every pair once: for i in range(n): for j in range(i + 1, n):
        if the two articles have the SAME outlet_id, or is_copy(...) says so,
        uf.union(i, j).  (Three Hindu stories are still one outlet.)
      - Build {root: [articles]} with uf.find(i) as the key (setdefault again),
        and return list(groups.values()).
    """
    uf = UnionFind(len(articles))
    n = len(articles)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = articles[i], articles[j]
            if a.outlet_id == b.outlet_id or is_copy(a, b, threshold):
                uf.union(i, j)
    groups: dict[int, list[EventArticle]] = {}
    for i, article in enumerate(articles):
        groups.setdefault(uf.find(i), []).append(article)
    return list(groups.values())


# ---- 3. save -------------------------------------------------------------------------
def save_sources(storage: Storage, event_id: int, groups: list[list[EventArticle]]) -> int:
    """Store the result for one event. Return the number of independent sources.

    TODO:
      - Number the groups from 1: for number, group in enumerate(groups, 1):
        UPDATE article_events SET source_group = ? WHERE event_id = ? AND article_id = ?
        for every article in the group (executemany works well).
      - UPDATE events SET independent_sources = ? WHERE id = ?   with len(groups).
      - commit, and return len(groups).
    """
    conn = storage.conn
    for number, group in enumerate(groups, 1):
        conn.executemany(
            "UPDATE article_events SET source_group = ? WHERE event_id = ? AND article_id = ?",
            [(number, event_id, a.id) for a in group],
        )
    conn.execute("UPDATE events SET independent_sources = ? WHERE id = ?", (len(groups), event_id))
    conn.commit()
    return len(groups)


# ---- given ---------------------------------------------------------------------------
def load_event_articles(storage: Storage, event_id: int) -> list[EventArticle]:
    """Given to you: the articles in one event. A JOIN reads two tables at once."""
    rows = storage.conn.execute(
        """SELECT a.id, a.outlet_id, a.title, a.body, a.content_hash, a.wire_hint
           FROM article_events ae JOIN articles a ON a.id = ae.article_id
           WHERE ae.event_id = ? ORDER BY a.id""",
        (event_id,),
    ).fetchall()
    return [EventArticle(*r) for r in rows]


def run_copies(storage: Storage, threshold: float = COPY_THRESHOLD) -> list[tuple[int, list[list[EventArticle]]]]:
    """Given to you: run copy detection on every event. Returns (event_id, groups) pairs."""
    results = []
    for (event_id,) in storage.conn.execute("SELECT id FROM events ORDER BY id").fetchall():
        groups = source_groups(load_event_articles(storage, event_id), threshold)
        save_sources(storage, event_id, groups)
        results.append((event_id, groups))
    log.info("Checked %d events for copies", len(results))
    return results
