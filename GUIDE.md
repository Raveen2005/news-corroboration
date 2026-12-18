# Build guide: stage 1, the collector

You build the collector yourself, one file at a time. Everything boring
(config loading, the command line, the database schema) is done. The parts
worth learning are left as `TODO`s with hints, and each has tests that
tell you when you're done.

**The loop for every step:**

1. Read the file's docstrings and TODOs.
2. Play with the library in a Python shell first (examples below).
3. Write the code.
4. Run that step's tests until they're green.
5. Commit: `git add -A && git commit -m "Step N: ..."`.

Right now `pytest` shows 18 failures. That's your progress bar: each step
turns a few red tests green. If you're stuck for more than ~30 minutes, the
`news-corroboration-solutions/` folder has working versions. Compare, don't copy.

---

## Step 0: set up (15 min)

```bash
cd news-corroboration
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pip install -e .
pytest                               # expect: 18 failed, 2 passed
```

Then put it on GitHub straight away (see "Pushing to GitHub" at the bottom),
so every step from here is a commit in your history. Recruiters do look at that.

## Step 1: check the feeds (20 min)

Open `config/feeds.yaml`. Read the comments, then:

```bash
python -m newscorr check-feeds
```

Wait, this needs `fetch.py` (step 5). Instead, check feeds by hand for now:
open each URL in your browser. You should see XML with `<item>` or `<entry>` tags.
Fix or `enabled: false` any that 404. Feed URLs change often, so this is normal
maintenance, not a bug. Come back and run `check-feeds` properly after step 5.

Also replace `YOUR_USERNAME` in `user_agent` with your GitHub username.

**Learn:** what RSS is, which outlets republish AFP/Reuters/AP (the `wires` lists).

## Step 2: feeds.py (1 hour)

```python
>>> import feedparser
>>> d = feedparser.parse("https://feeds.bbci.co.uk/news/world/rss.xml")
>>> len(d.entries)
>>> d.entries[0].keys()
>>> d.entries[0].published_parsed
>>> from urllib.parse import urlsplit, parse_qsl
>>> urlsplit("http://Example.com/a?utm_source=rss&id=7#top")
>>> parse_qsl("utm_source=rss&id=7")
```

Write `normalize_url` then `parse_feed`. Test: `pytest tests/test_feeds.py -v`

**Learn:** URL anatomy, why deduplication starts with clean keys, UTC timestamps
(the test checks Sri Lanka time +05:30 converts correctly).

## Step 3: storage.py (1 hour)

Read `SCHEMA` carefully first. Then write `sha256`, `has_url`, `add_article`.

```python
>>> import sqlite3
>>> c = sqlite3.connect(":memory:")
>>> c.execute("CREATE TABLE t (url TEXT UNIQUE)")
>>> c.execute("INSERT OR IGNORE INTO t VALUES (?)", ("a",)).rowcount   # 1
>>> c.execute("INSERT OR IGNORE INTO t VALUES (?)", ("a",)).rowcount   # 0
```

Test: `pytest tests/test_storage.py -v`

**Learn:** UNIQUE constraints, `?` placeholders (and why f-strings in SQL are
dangerous), upserts, content hashing. Install "DB Browser for SQLite" to look
inside `data/news.db` later.

## Step 4: extract.py (30 min)

```python
>>> import trafilatura
>>> html = open("tests/fixtures/sample_article.html").read()
>>> print(trafilatura.extract(html))
>>> import re
>>> re.search(r"\((AFP|Reuters)\)", "COLOMBO (AFP) - Rain").group(1)
```

Test: `pytest tests/test_extract.py -v`

**Learn:** boilerplate removal, regex groups. Try trafilatura on a real
article URL too: `trafilatura.extract(trafilatura.fetch_url(url))`.

## Step 5: fetch.py (1 hour)

```python
>>> from urllib.robotparser import RobotFileParser
>>> p = RobotFileParser()
>>> p.parse(["User-agent: *", "Disallow: /private/"])
>>> p.can_fetch("MyBot", "https://x.com/private/1")   # False
```

Also open `https://www.bbc.co.uk/robots.txt` in a browser and read it.

Test: `pytest tests/test_fetch.py -v`. Now go back and run
`python -m newscorr check-feeds` for real.

**Learn:** robots.txt, rate limiting, caching, why tests replace the network
(look at `OfflineFetcher` in the test file: it overrides `_raw_get`).

## Step 6: collector.py (1.5 hours)

The TODO in `collect_feed` lists A-D in order. Test:
`pytest tests/test_collector.py -v`. Read `FakeFetcher` in that test file:
this pattern (passing in a dependency so tests can swap it) is called
dependency injection, and it's worth being able to explain in an interview.

When `pytest` is all green:

```bash
python -m newscorr collect -v      # first real run, takes a few minutes (polite delays!)
python -m newscorr stats
```

Look at rows with `status = 'no_text'` or `'blocked'`. Those are the outlets
to investigate (JavaScript-heavy page? paywall? robots.txt?).

## Step 7: run it every 15 minutes

Simplest first: leave `python -m newscorr collect --loop` running in a terminal.

Better, once that works:

- **Linux / macOS (cron):** `crontab -e`, then add
  `*/15 * * * * cd /full/path/news-corroboration && .venv/bin/python -m newscorr collect >> data/collect.log 2>&1`
- **Windows:** Task Scheduler, "Create Basic Task", action
  `C:\full\path\news-corroboration\.venv\Scripts\python.exe` with arguments
  `-m newscorr collect` and "Start in" set to the project folder, then set it
  to repeat every 15 minutes.

Why not GitHub Actions for collecting? Each Actions run starts on a fresh
machine, so the SQLite file would vanish between runs. That's the moment to
move to a hosted Postgres (later in the project). Until then, a laptop or a
free-tier VM collecting for 2-3 weeks gives you plenty of data for clustering.
GitHub Actions *is* used here for something else: running your tests on every push
(`.github/workflows/tests.yml`).

---

## Step 8: cluster.py, from notebook to real code (2 hours)

In `notebooks/01_embeddings.ipynb` you embedded headlines and grouped them
with `AgglomerativeClustering`. Now the same idea becomes a tested module.

Install the new dependencies first: `pip install -r requirements.txt`.

Open `src/newscorr/cluster.py` and do the TODOs top to bottom:

1. `text_for_embedding`: title + the first 300 characters of the body, so
   vague or long headlines still land in the right group.
2. `load_recent_articles`: only the last 48 hours, so last month's flood
   doesn't join today's.
3. `embed`: one batch call to the embedder.
4. `cluster_embeddings`: the notebook code, plus the 0 and 1 article cases.
5. `group_clusters`: keep groups that 2+ *different* outlets reported.
6. `save_events`: write the `events` and `article_events` tables (read them in
   `SCHEMA` in storage.py first).

Test: `pytest tests/test_cluster.py -v`. Read `FakeEmbedder` in that file: it
is the same dependency-injection trick as `FakeFetcher`, so the tests never
download a model.

When it's all green, run it on your real data:

```bash
python -m newscorr cluster
python -m newscorr cluster --threshold 0.3     # stricter: fewer, tighter events
python -m newscorr cluster --hours 24
```

```python
>>> import numpy as np
>>> a, b = np.array([1.0, 0]), np.array([0.8, 0.6])
>>> 1 - a @ b          # cosine distance of two unit vectors: 0.2
```

**Learn:** embeddings, cosine distance, hierarchical (agglomerative)
clustering, why a distance threshold beats picking the number of clusters,
precision vs recall (lower threshold = purer events but more missed articles),
many-to-many link tables.

---

## Step 9: copies.py, how many sources are really independent? (2 hours)

Step 8 says "4 outlets reported the climate fund story". But if Ada Derana
copied the BBC and The Island copied Al Jazeera, that's **2 independent
sources**. Ten sites repeating one AFP story is still one source. This step
turns "count the websites" into "count the sources".

No new dependencies. Open `src/newscorr/copies.py` and do the TODOs in order:

1. `shingles`: chop a text into overlapping 5-word chunks.
2. `jaccard`: how much two sets of chunks overlap (0 to 1).
3. `is_copy`: same hash (step 3), same wire credit (step 4), same headline,
   or a shingle Jaccard of 0.6 or more.
4. `UnionFind.find` and `union`: join copies into groups, so that if A copied
   B and B copied C, all three end up together.
5. `source_groups`: compare every pair in an event and build the groups.
6. `save_sources`: write `events.independent_sources` and
   `article_events.source_group`.

```python
>>> {1, 2, 3} & {2, 3, 4}      # intersection: {2, 3}
>>> {1, 2, 3} | {2, 3, 4}      # union: {1, 2, 3, 4}
>>> words = "the cat sat on the mat".split()
>>> [" ".join(words[i:i + 3]) for i in range(len(words) - 2)]
```

Test: `pytest tests/test_copies.py -v`. Then on real data:

```bash
python -m newscorr cluster      # make fresh events first
python -m newscorr copies
```

Your existing news.db gets the two new columns automatically: read
`Storage._migrate` in storage.py to see how (`ALTER TABLE`).

**Learn:** shingling, Jaccard similarity, union-find (disjoint sets), why
O(n²) pair comparison is fine for small events (and why MinHash exists for
when it isn't), database migrations.

---

## Pushing to GitHub

1. On github.com, click **New repository**. Name it `news-corroboration`.
   Leave "Add a README" **unticked** (you already have one).
2. In the project folder:

```bash
git init
git add -A
git commit -m "Project skeleton: config, tests, collector TODOs"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/news-corroboration.git
git push -u origin main
```

3. Check the **Actions** tab. Tests will be red until you finish the steps,
   then green. That green badge at the end is a nice thing to show.

Do **not** copy the `news-corroboration-solutions` folder into the repo.
`.gitignore` already keeps `data/news.db` out, so article text is never published.
