"""Registro de coletores genéricos. Novos tipos: implementar `async def f(ctx, params) -> list[Candidate]`
e registrar aqui; fontes os referenciam por `type` em config/sources.yaml."""
from .base import Candidate, Ctx, DAY_PRECISION, PUBLICATION_KINDS
from .feeds import collect_rss
from .pages import collect_html_links
from .indexes import collect_gdelt, collect_google_news
from .sitemaps import collect_news_sitemap, collect_sitemap_archive
from .wordpress import collect_wp

PER_SOURCE = {
    "rss": collect_rss,
    "wp_api": collect_wp,
    "news_sitemap": collect_news_sitemap,
    "sitemap_archive": collect_sitemap_archive,
    "google_news": collect_google_news,
    "html_links": collect_html_links,
}
GLOBAL = {"gdelt": collect_gdelt}

__all__ = ["Candidate", "Ctx", "PER_SOURCE", "GLOBAL", "PUBLICATION_KINDS", "DAY_PRECISION"]
