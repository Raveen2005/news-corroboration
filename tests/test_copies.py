"""Step 9: copy detection inside an event."""

import pytest

from newscorr.copies import (
    EventArticle,
    UnionFind,
    is_copy,
    jaccard,
    run_copies,
    save_sources,
    shingles,
    source_groups,
)
from newscorr.storage import Storage

STORY = ("Five countries will be the first to receive money from the UN loss and damage "
         "fund, which was set up to help poor nations recover from climate disasters. "
         "The board approved a first tranche of 84 million dollars on Wednesday.")
OTHER = ("Officials in Geneva said on Wednesday that payments from the new climate fund "
         "would begin next month, with Pacific island states among those chosen first.")


def ea(id, outlet, title="Title", body=None, content_hash=None, wire_hint=None):
    return EventArticle(id=id, outlet_id=outlet, title=title, body=body,
                        content_hash=content_hash, wire_hint=wire_hint)


# ---- shingles ---------------------------------------------------------------------
def test_shingles_are_overlapping_chunks():
    assert shingles("The cat sat on the mat!", k=3) == {
        "the cat sat", "cat sat on", "sat on the", "on the mat"}


def test_shingles_short_and_empty_text():
    assert shingles("Breaking news", k=5) == {"breaking news"}
    assert shingles("", k=5) == set()
    assert shingles(None) == set()


# ---- jaccard -------------------------------------------------------------------------
def test_jaccard_values():
    assert jaccard({1, 2, 3}, {2, 3, 4}) == 0.5
    assert jaccard({"a"}, {"a"}) == 1.0
    assert jaccard({"a"}, {"b"}) == 0.0
    assert jaccard(set(), set()) == 0.0


# ---- is_copy -----------------------------------------------------------------------
def test_same_hash_is_a_copy():
    assert is_copy(ea(1, "a", content_hash="abc"), ea(2, "b", content_hash="abc"))


def test_missing_hashes_are_not_a_match():
    assert not is_copy(ea(1, "a", title="One"), ea(2, "b", title="Two"))


def test_same_wire_is_one_source():
    assert is_copy(ea(1, "a", title="X", wire_hint="AFP"), ea(2, "b", title="Y", wire_hint="AFP"))
    assert not is_copy(ea(1, "a", title="X", wire_hint="AFP"), ea(2, "b", title="Y", wire_hint="Reuters"))


def test_same_headline_ignoring_case_and_punctuation():
    assert is_copy(ea(1, "a", title="Five countries first to receive cash!"),
                   ea(2, "b", title="five countries first to receive cash"))


def test_lightly_edited_body_is_a_copy():
    edited = STORY.replace("Wednesday", "Wednesday evening")
    assert is_copy(ea(1, "a", title="A", body=STORY), ea(2, "b", title="B", body=edited))


def test_independent_reporting_is_not_a_copy():
    assert not is_copy(ea(1, "a", title="A", body=STORY), ea(2, "b", title="B", body=OTHER))


# ---- UnionFind ------------------------------------------------------------------------
def test_union_find_joins_chains():
    uf = UnionFind(4)
    uf.union(0, 1)
    uf.union(1, 2)                       # 0-1 and 1-2, so 0 and 2 are together too
    assert uf.find(0) == uf.find(2)
    assert uf.find(3) != uf.find(0)


# ---- source_groups --------------------------------------------------------------------
def test_climate_fund_example_is_two_sources():
    articles = [
        ea(1, "bbc", title="Five countries first to receive cash from UN fund", body=STORY),
        ea(2, "adaderana", title="Five countries first to receive cash from UN fund"),
        ea(3, "aljazeera", title="New climate fund approves first tranche", body=OTHER),
        ea(4, "island", title="New climate fund approves first tranche"),
    ]
    groups = source_groups(articles)
    assert sorted(sorted(a.outlet_id for a in g) for g in groups) == [
        ["adaderana", "bbc"], ["aljazeera", "island"]]


def test_same_outlet_counts_once():
    groups = source_groups([ea(1, "thehindu", title="A"), ea(2, "thehindu", title="B"),
                            ea(3, "bbc", title="C")])
    assert len(groups) == 2


# ---- save + run -----------------------------------------------------------------------
@pytest.fixture
def storage():
    s = Storage(":memory:")
    yield s
    s.close()


def make_event(storage, rows):
    """rows: (url, outlet, title, body). Creates the articles and one event linking them."""
    for url, outlet, title, body in rows:
        storage.add_article(outlet_id=outlet, url=url, title=title, feed_summary=None, body=body,
                            published_at=None, wire_hint=None, status="ok")
    cur = storage.conn.execute(
        "INSERT INTO events (created_at, headline, n_articles, n_outlets) VALUES ('now', 'h', ?, ?)",
        (len(rows), len({r[1] for r in rows})))
    ids = [r[0] for r in storage.conn.execute("SELECT id FROM articles ORDER BY id")]
    storage.conn.executemany("INSERT INTO article_events (event_id, article_id) VALUES (?, ?)",
                             [(cur.lastrowid, i) for i in ids])
    storage.conn.commit()
    return cur.lastrowid


def test_save_sources_writes_count_and_groups(storage):
    event_id = make_event(storage, [("u1", "bbc", "A", STORY), ("u2", "adaderana", "B", STORY),
                                    ("u3", "aljazeera", "C", OTHER)])
    groups = [[ea(1, "bbc"), ea(2, "adaderana")], [ea(3, "aljazeera")]]
    assert save_sources(storage, event_id, groups) == 2
    assert storage.conn.execute("SELECT independent_sources FROM events").fetchone()[0] == 2
    rows = dict(storage.conn.execute("SELECT article_id, source_group FROM article_events").fetchall())
    assert rows[1] == rows[2] != rows[3]


def test_run_copies_end_to_end(storage):
    make_event(storage, [("u1", "bbc", "Climate fund pays out", STORY),
                         ("u2", "adaderana", "Five nations get UN cash", STORY),  # identical body
                         ("u3", "aljazeera", "Geneva fund news", OTHER)])
    results = run_copies(storage)
    assert len(results) == 1
    row = storage.conn.execute("SELECT n_outlets, independent_sources FROM events").fetchone()
    assert (row[0], row[1]) == (3, 2)
