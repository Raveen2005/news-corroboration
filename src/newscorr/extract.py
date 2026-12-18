"""STEP 4: Extract the main text of an article page, plus a cheap wire-agency hint.

Tests that check this file:  pytest tests/test_extract.py
"""

from __future__ import annotations

import re

import trafilatura

# Matches common wire credits such as "(AFP) -", "COLOMBO (Reuters) -", "(PTI)",
# or the agency written out in full. Group 1 = short form, group 2 = long form.
WIRE_PATTERN = re.compile(
    r"\((AFP|Reuters|AP|PTI|IANS|Xinhua|ANI|dpa|PA)\)|"
    r"\b(Agence France-Presse|Associated Press|Press Trust of India)\b",
    re.IGNORECASE,
)
CANONICAL_WIRE = {
    "afp": "AFP", "agence france-presse": "AFP",
    "ap": "AP", "associated press": "AP",
    "pti": "PTI", "press trust of india": "PTI",
    "reuters": "Reuters", "ians": "IANS", "xinhua": "Xinhua",
    "ani": "ANI", "dpa": "dpa", "pa": "PA",
}


def extract_text(html: str, url: str | None = None) -> str | None:
    """Main article body as plain text, or None if nothing useful is found.

    TODO: call trafilatura.extract(html, url=url, include_comments=False,
    include_tables=False, favor_precision=True) and return the result.
    Then open tests/fixtures/sample_article.html and compare it with what
    trafilatura returns. That is the whole trick behind "boilerplate removal".
    """
    return trafilatura.extract(html, url=url, include_comments=False,
                               include_tables=False, favor_precision=True)


def detect_wire(text: str | None) -> str | None:
    """Return the wire agency credited near the start of the text, e.g. "AFP", else None.

    Only a hint. Step 4 of the 12-week plan (copy detection) compares texts properly.

    TODO:
      - Return None for empty text.
      - Search only the first 600 characters: WIRE_PATTERN.search(text[:600]).
      - If there is a match, name = match.group(1) or match.group(2),
        and return CANONICAL_WIRE[name.lower()] so "reuters" becomes "Reuters".
    """
    if not text:
        return None                              # nothing to search
    match = WIRE_PATTERN.search(text[:600])      # only look near the start
    if match:
        name = match.group(1) or match.group(2)  # short form like (AFP), or long form
        return CANONICAL_WIRE[name.lower()]      # "reuters" -> "Reuters"
    return None
