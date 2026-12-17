"""Step 1: the real config file loads and looks sane."""

from pathlib import Path

from newscorr.config import load_config

CONFIG = Path(__file__).parent.parent / "config" / "feeds.yaml"


def test_config_loads():
    cfg = load_config(CONFIG)
    assert len(cfg.enabled_outlets) >= 8
    assert all(o.feeds for o in cfg.outlets)
    assert all(url.startswith("https://") for o in cfg.outlets for url in o.feeds)
