"""Tipos comuns dos coletores."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ..config import Config, Source
from ..net import Fetcher

# Confiabilidade do tipo de data (o que ela representa):
#   published  data de publicação declarada pelo veículo (RSS pubDate, WP date_gmt, news:publication_date, JSON-LD)
#   url        data de publicação contida na URL (precisão de dia)
#   bucket     sitemap diário de publicação (precisão de dia)
#   gn         data de publicação informada pelo Google News
#   updated    data de atualização (NÃO usada como publicação)
#   lastmod    última modificação do sitemap (NÃO usada como publicação)
#   indexed    data de indexação (GDELT seendate) (NÃO usada como publicação)
PUBLICATION_KINDS = {"published", "url", "bucket", "gn"}
DAY_PRECISION = {"url", "bucket"}


@dataclass
class Candidate:
    source_id: str
    url: str
    title: str = ""
    published: datetime | None = None
    date_kind: str = ""
    via: str = ""
    original: bool = True          # False => link é redirecionamento do Google News
    slug: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class Ctx:
    cfg: Config
    fetcher: Fetcher
    source: Source | None
    date_from: date
    date_to: date
    categories: list[str]
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def tz(self) -> ZoneInfo:
        return self.cfg.tz

    @property
    def start_utc(self) -> datetime:
        return datetime.combine(self.date_from, datetime.min.time(), self.tz).astimezone(timezone.utc)

    @property
    def end_utc(self) -> datetime:
        return datetime.combine(self.date_to + timedelta(days=1), datetime.min.time(), self.tz).astimezone(timezone.utc)

    def ttl_for_day(self, d: date) -> float:
        c = self.cfg.settings["cache"]
        today = datetime.now(self.tz).date()
        return c["ttl_past_seconds"] if d < today - timedelta(days=1) else c["ttl_recent_seconds"]

    @property
    def ttl_recent(self) -> float:
        return self.cfg.settings["cache"]["ttl_recent_seconds"]

    @property
    def ttl_range(self) -> float:
        return self.ttl_for_day(self.date_to)

    def days(self, pad_before: int = 0) -> list[date]:
        n = (self.date_to - self.date_from).days
        return [self.date_from - timedelta(days=pad_before) + timedelta(days=i) for i in range(n + 1 + pad_before)]
