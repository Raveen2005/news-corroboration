# News Corroboration Engine

When a story appears on one news site, how many *independent* outlets are
reporting the same thing? This project collects news from ~10 English-language
outlets (Sri Lankan and international), groups articles about the same event,
detects wire copies (one AFP story printed by five papers is one source, not
five), checks whether the outlets' claims agree, and shows each story with a
confidence score, a short original summary, and links back to the originals.

> **Status:** Stage 1 of 8, the collector. See the [roadmap](#roadmap).

## How it works (stage 1)

```
config/feeds.yaml ──► poll RSS feeds every 15 min ──► new article URLs
                                                         │
                         robots.txt allows it? ◄─────────┘
                                │ yes
                                ▼
               download page ──► extract main text (trafilatura)
                                │
                                ▼
                    SQLite: data/news.db (articles, feed_state, runs)
```

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pip install -e .                   # makes `python -m newscorr` work from anywhere

pytest                             # run the tests
python -m newscorr check-feeds     # test every feed URL in config/feeds.yaml
python -m newscorr collect         # one collection run
python -m newscorr collect --loop  # keep collecting every 15 minutes
python -m newscorr stats           # what's in the database
```

## Project layout

```
config/feeds.yaml        outlets, feed URLs, known wire partners, polite-fetch settings
src/newscorr/
  config.py              loads feeds.yaml into dataclasses
  feeds.py               RSS parsing + URL normalisation
  fetch.py               polite HTTP: robots.txt, User-Agent, per-site delay
  extract.py             article text extraction + wire-credit hint
  storage.py             SQLite schema and queries
  collector.py           one full run: feeds -> pages -> database
  __main__.py            command line (collect / check-feeds / stats)
tests/                   pytest tests; no internet needed, all fixtures are local
data/                    the SQLite database (git-ignored)
```

## Design choices

- **RSS first, scraping second.** Feeds are published for machines to read, so
  they are the polite way to learn about new stories. We only download an
  article page to read its text, and only if `robots.txt` allows it.
- **Polite by default.** An honest User-Agent, one request every 3 seconds per
  site, conditional GETs (ETag / Last-Modified) so an unchanged feed costs a
  tiny 304 reply.
- **SQLite.** One file, no server, built into Python. Enough for this scale;
  the schema is plain SQL so moving to Postgres for a hosted API is easy.
- **Testable without the internet.** The collector takes any object with a
  `get()` method, so tests pass a fake fetcher with saved pages.

## Ethics and copyright

Full article text is stored **only locally** for analysis (clustering, copy
detection, claim checking). The public site will show only titles, a short
original summary, a confidence score and links to the original articles.
The database is git-ignored and is never published.

## Roadmap

1. ✅ Choose outlets and RSS feeds, note wire syndication
2. 🔨 Collector: RSS polling, text extraction, storage, scheduling
3. Cluster articles about the same event (sentence embeddings)
4. Detect wire copies and near-duplicates
5. Extract claims from each article
6. Check claims across outlets with NLI (agree / contradict / unrelated)
7. FastAPI backend + frontend with confidence scores
8. Evaluation and write-up
