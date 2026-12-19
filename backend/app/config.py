"""Carrega e valida a configuração (settings, países, categorias, fontes)."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import yaml

# Recursos do aplicativo (somente leitura) × dados do usuário. Código-fonte: tudo em backend/ (como sempre).
# Executável (PyInstaller): recursos na pasta da versão (`_internal`), dados em %LOCALAPPDATA%\NewsSearch (ou
# NEWS_SEARCH_HOME), que sobrevivem a atualizações, reparos e desinstalação.
FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = Path(__file__).resolve().parent.parent          # backend/ (executável: _internal/)
ROOT_DIR = BASE_DIR if FROZEN else BASE_DIR.parent         # VERSION e frontend/dist
CONFIG_DIR = BASE_DIR / "config"


def _home() -> Path:
    env = os.environ.get("NEWS_SEARCH_HOME")
    if env:
        return Path(env)
    if FROZEN:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "NewsSearch"
    return BASE_DIR


HOME = _home()  # data/ (SQLite, atualização, logs) e models/ (IA local)


def config_path(name: str) -> Path:
    """Arquivo de configuração: cópia editada pelo usuário em HOME/config (executável) prevalece sobre a embutida."""
    if HOME != BASE_DIR and (HOME / "config" / name).is_file():
        return HOME / "config" / name
    return CONFIG_DIR / name

COLLECTOR_TYPES = {"rss", "wp_api", "news_sitemap", "sitemap_archive", "google_news", "gdelt", "html_links"}

# Edições do Google News por (país do veículo, idioma)
GN_EDITIONS = {
    ("BR", "pt"): "hl=pt-BR&gl=BR&ceid=BR:pt-419",
    ("AO", "pt"): "hl=pt-PT&gl=PT&ceid=PT:pt-150",
    ("US", "en"): "hl=en-US&gl=US&ceid=US:en",
    ("ES", "es"): "hl=es&gl=ES&ceid=ES:es",
}


@dataclass
class Source:
    id: str
    name: str
    country: str
    lang: str
    domains: list[str]
    site: str
    weight: float = 0.7
    volume: str = "medium"
    priors: dict[str, float] = field(default_factory=dict)
    exclude_url_patterns: list[re.Pattern] = field(default_factory=list)
    collectors: list[dict] = field(default_factory=list)
    max_concurrency: int | None = None
    meta_date_regex: str | None = None
    access_check: str | None = None   # página do veículo consultada só para diagnosticar bloqueio de acesso
    # acesso padrão do veículo: {model: free|paid|hybrid, paywall: registration|metered|hard, marks_paywall: bool}
    access: dict = field(default_factory=dict)
    # domínios de OUTROS veículos sob os domínios deste (ex.: cincodias.elpais.com sob elpais.com): calculado na carga
    foreign_domains: list[str] = field(default_factory=list)

    def owns_host(self, host: str) -> bool:
        """Determinístico: o host pertence ao veículo cujo domínio cadastrado é o mais específico."""
        host = (host or "").lower()
        under = lambda d: host == d or host.endswith("." + d)  # noqa: E731
        return any(under(d) for d in self.domains) and not any(under(d) for d in self.foreign_domains)

    @property
    def gn_edition(self) -> str:
        return GN_EDITIONS.get((self.country, self.lang), "hl=en-US&gl=US&ceid=US:en")


@dataclass
class Country:
    code: str
    name: str
    timezone: str
    terms: list[str]


@dataclass
class Category:
    id: str
    name: str
    prototypes: list[str]
    keywords: dict[str, float]
    negative_terms: list[str]
    google_news_terms: dict[str, list[str]]
    lexicon_gate: dict = field(default_factory=dict)
    # interseção de temas: {groups: [[termos], [termos]], factor, bonus} — todos os grupos precisam aparecer no título
    gate_all: dict = field(default_factory=dict)


@dataclass
class Config:
    settings: dict
    countries: dict[str, Country]
    categories: dict[str, Category]
    noise: dict
    filters: dict
    sources: dict[str, Source]
    geo: dict = field(default_factory=dict)   # gazetteer de eventos, regiões e seções de URL

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.settings.get("timezone", "America/Sao_Paulo"))

    def source_tz(self, src: Source) -> ZoneInfo:
        """Fuso do país do veículo (datas de página publicadas sem fuso)."""
        return ZoneInfo(self.countries[src.country].timezone)

    def source_for_url(self, url: str) -> str | None:
        """Id do veículo dono do link (domínio mais específico do cadastro) ou None."""
        host = (urlsplit(url).hostname or "").lower()
        return next((s.id for s in self.sources.values() if s.owns_host(host)), None)

    def allowed_hosts(self) -> set[str]:
        """Allowlist anti-SSRF: domínios das fontes + hosts dos endpoints configurados + serviços de índice."""
        hosts = {"news.google.com", "api.gdeltproject.org", "api.bcra.gob.ar", "www.bna.ao",
                 "www4.bcb.gov.br"}  # índices + câmbio oficial
        for s in self.sources.values():
            hosts.update(s.domains)
            for c in s.collectors:
                for u in c.get("urls", []) + [c.get("base", ""), c.get("template", "")]:
                    m = re.match(r"https?://([^/:?]+)", u or "")
                    if m:
                        hosts.add(m.group(1).lower())
        from .almanac import hosts as almanac_hosts  # painéis de tempo, Doodles e agenda
        hosts |= almanac_hosts()
        return hosts


def _load(name: str) -> dict:
    with open(config_path(name), encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _access(s: dict) -> dict:
    a = dict(s.get("access") or {})
    if a.get("model") not in ("free", "paid", "hybrid"):
        raise ValueError(f"Fonte {s['id']}: access.model deve ser free, paid ou hybrid")
    if a.get("paywall") not in (None, "registration", "metered", "hard"):
        raise ValueError(f"Fonte {s['id']}: access.paywall inválido")
    if a["model"] != "free" and not a.get("paywall"):
        raise ValueError(f"Fonte {s['id']}: veículo {a['model']} precisa de access.paywall")
    return a


def _link_domains(sources: dict[str, Source]):
    """Origem = cadastro: cada domínio pertence a um único veículo. Domínio repetido é erro de cadastro; domínio de um
    veículo dentro do domínio de outro (edição/subsidiária, ex.: Cinco Días em elpais.com) fica excluído do mais amplo."""
    owner: dict[str, str] = {}
    for s in sources.values():
        for d in s.domains:
            if d in owner and owner[d] != s.id:
                raise ValueError(f"Domínio {d} cadastrado em duas fontes: {owner[d]} e {s.id}")
            owner[d] = s.id
    for s in sources.values():
        s.foreign_domains = sorted({d for d, sid in owner.items() if sid != s.id
                                    and any(d.endswith("." + mine) for mine in s.domains)})


@lru_cache(maxsize=1)
def get_config() -> Config:
    settings = _load("settings.yaml")
    countries = {c["code"]: Country(c["code"], c["name"], c.get("timezone", "UTC"), c.get("terms", []))
                 for c in _load("countries.yaml")["countries"]}
    cat_doc = _load("categories.yaml")
    categories = {}
    for c in cat_doc["categories"]:
        categories[c["id"]] = Category(
            id=c["id"], name=c["name"], prototypes=c.get("prototypes", []),
            keywords={str(k): float(v) for k, v in (c.get("keywords") or {}).items()},
            negative_terms=c.get("negative_terms", []),
            google_news_terms=c.get("google_news_terms", {}),
            lexicon_gate=c.get("lexicon_gate") or {},
            gate_all=c.get("gate_all") or {},
        )
    sources = {}
    for s in _load("sources.yaml")["sources"]:
        if s["country"] not in countries:
            raise ValueError(f"Fonte {s['id']}: país desconhecido {s['country']}")
        for c in s.get("collectors", []):
            if c.get("type") not in COLLECTOR_TYPES:
                raise ValueError(f"Fonte {s['id']}: coletor inválido {c.get('type')}")
        sources[s["id"]] = Source(
            id=s["id"], name=s["name"], country=s["country"], lang=s["lang"],
            domains=[d.lower() for d in s["domains"]], site=s.get("site", s["domains"][0]),
            weight=float(s.get("weight", 0.7)), volume=s.get("volume", "medium"),
            priors=s.get("priors", {}) or {},
            exclude_url_patterns=[re.compile(p, re.I) for p in s.get("exclude_url_patterns", [])],
            collectors=s.get("collectors", []),
            max_concurrency=s.get("max_concurrency"),
            meta_date_regex=s.get("meta_date_regex"),
            access_check=s.get("access_check"),
            access=_access(s),
        )
    _link_domains(sources)
    cdoc = _load("countries.yaml")
    geo = {"names": {c.code: c.name for c in countries.values()},
           "terms": {c.code: c.terms for c in countries.values()},
           "regions": cdoc.get("event_regions", []),
           "domestic": cdoc.get("domestic_sections", {}),
           "international": cdoc.get("international_sections", [])}
    for e in cdoc.get("event_gazetteer", []):
        geo["names"][str(e["code"])] = e["name"]   # str(): YAML lê NO (Noruega) como booleano
        geo["terms"][str(e["code"])] = e["terms"]
    return Config(settings, countries, categories, cat_doc.get("noise", {}), cat_doc.get("filters", {}), sources, geo)
