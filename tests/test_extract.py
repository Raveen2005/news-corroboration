"""Step 4: getting article text out of HTML."""

from pathlib import Path

from newscorr.extract import detect_wire, extract_text

FIXTURES = Path(__file__).parent / "fixtures"


def test_extract_text_keeps_story_drops_menus():
    text = extract_text((FIXTURES / "sample_article.html").read_text())
    assert "12,000 people were affected" in text
    assert "Home | World" not in text


def test_detect_wire():
    assert detect_wire("COLOMBO (AFP) - Heavy rain") == "AFP"
    assert detect_wire("NEW DELHI (reuters) - Talks") == "Reuters"
    assert detect_wire("Reporting by the Associated Press.") == "AP"
    assert detect_wire("Our own reporter writes") is None
    assert detect_wire(None) is None
