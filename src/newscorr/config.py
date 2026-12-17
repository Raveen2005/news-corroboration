"""Load and validate config/feeds.yaml into plain dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Outlet:
    id: str
    name: str
    country: str
    feeds: list[str]
    wires: list[str] = field(default_factory=list)
    enabled: bool = True


@dataclass(frozen=True)
class Settings:
    user_agent: str
    poll_interval_minutes: int = 15
    request_timeout_seconds: int = 20
    per_host_delay_seconds: float = 3.0
    max_new_articles_per_feed: int = 30
    database_path: str = "data/news.db"


@dataclass(frozen=True)
class Config:
    settings: Settings
    outlets: list[Outlet]

    @property
    def enabled_outlets(self) -> list[Outlet]:
        return [o for o in self.outlets if o.enabled]


def load_config(path: str | Path = "config/feeds.yaml") -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    settings = Settings(**raw.get("settings", {}))
    outlets = [Outlet(**o) for o in raw.get("outlets", [])]

    ids = [o.id for o in outlets]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"Duplicate outlet ids in config: {sorted(duplicates)}")
    return Config(settings=settings, outlets=outlets)
