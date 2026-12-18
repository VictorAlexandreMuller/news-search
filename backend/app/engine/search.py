"""Motor de pesquisa: coleta paralela isolada por fonte -> fusão/resolução -> validação de datas ->
classificação -> metadados -> deduplicação -> ranking -> tradução -> validação de links."""
from __future__ import annotations

import asyncio
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import numpy as np

from ..collectors import GLOBAL, PER_SOURCE, PUBLICATION_KINDS, Candidate, Ctx
from ..collectors.metadata import fetch_meta
from ..config import Config, Source, get_config
from ..net import Blocked, FetchError, Fetcher, status_kind
from ..store import get_store
from ..textutil import canonical_url, fold, jaccard, key_tokens, parse_dt, strip_source_suffix, url_key
from . import access as acc
from .classify import Classifier
from .nlp import Embedder, Translator

DATE_RANK = {"published": 5, "url": 4, "gn": 3, "bucket": 2, "updated": 1, "lastmod": 0, "indexed": 0, "": -1}
TITLE_RANK = {"wp_api": 3, "rss": 3, "news_sitemap": 3, "meta": 3, "sitemap_archive": 3, "html_links": 3,
              "arquivo": 2, "google_news": 2, "gdelt": 1}
JUNK_TITLES = ("pagina nao encontrada", "page not found", "404", "paixao pela imprensa", "artigos lusa",
               "ultimas noticias", "latest news", "ultimas noticias de", "home", "inicio", "portada")


@dataclass
class Item:
    source: Source
    url: str
    title: str = ""
    title_via: str = ""
    published: datetime | None = None
    date_kind: str = ""
    vias: set = field(default_factory=set)
    original: bool = True
    slug: str = ""
    gn_url: str = ""
    cls: dict | None = None
    rel: float = 0.0
    event_countries: list = field(default_factory=list)
    title_pt: str = ""
    link_status: str = ""
    event: dict | None = None
    access: dict | None = None      # engine/access.resolve: status, basis, evidence
    free_alt: dict | None = None    # mesmo acontecimento em veículo gratuito (quando esta exige assinatura)

    @classmethod
    def from_cand(cls, c: Candidate, src: Source) -> "Item":
        title = strip_source_suffix(c.title, [src.name, src.site]) if c.title else ""
        return cls(src, c.url if not c.original else canonical_url(c.url), title, c.via if title else "",
                   c.published, c.date_kind, {c.via}, c.original, c.slug)

    def absorb(self, o: "Item"):
        self.vias |= o.vias
        if o.title and TITLE_RANK.get(o.title_via, 0) > TITLE_RANK.get(self.title_via, 0):
            self.title, self.title_via = o.title, o.title_via
        if DATE_RANK.get(o.date_kind, -1) > DATE_RANK.get(self.date_kind, -1):
            self.published, self.date_kind = o.published, o.date_kind
        if not self.original and o.original:
            self.gn_url, self.url, self.original, self.slug = self.url, o.url, True, o.slug
        elif self.original and not o.original and not self.gn_url:
            self.gn_url = o.url

    @property
    def text(self) -> str:
        return self.title or self.slug


RESTRICTED = {"assinatura", "limitado"}  # exigem (ou podem exigir) assinatura paga
FREE_EQUIV = 0.05  # diferença máxima de relevância para a alternativa gratuita ser considerada equivalente

LIVE_RANGE_TYPES = {"wp_api", "sitemap_archive", "html_links", "gdelt", "google_news"}  # consultam por período
STATE_LABELS = {
    "operacional": "consultada com sucesso",
    "parcial": "parcialmente operacional",
    "sem notícias": "consultada, sem notícias no período",
    "sem cobertura": "consultada, mas os métodos disponíveis não alcançam o período",
    "bloqueada": "bloqueada (robots.txt ou bloqueio de acesso do veículo)",
    "temporária": "temporariamente indisponível",
    "sem método": "sem método estruturado autorizado; depende de índice externo (indisponível agora)",
}


class SearchJob:
    def __init__(self, req: dict):
        self.cfg: Config = get_config()
        self.req = req
        self.date_from: date = req["date_from"]
        self.date_to: date = req["date_to"]
        self.categories: list[str] = req["categories"]
        self.sources: list[Source] = [self.cfg.sources[s] for s in req["sources"]]
        self.sort = req.get("sort", "relevance")
        self.free_only = bool(req.get("free_only"))
        self.status = "running"
        self.stage = "iniciando"
        self.done_sources = 0
        self.source_status: dict[str, dict] = {}
        self.result: dict | None = None
        self.rev = 0
        self.error: str | None = None
        self.started = time.time()
        self.timings: dict[str, float] = {}
        self.items: list[Item] = []
        self.seen_keys: dict[str, set] = defaultdict(set)
        self.meta_used: Counter = Counter()
        self.dirty = False
        self.store = get_store()
        self._rank_lock = threading.Lock()
        self.archive_on = bool(self.cfg.settings.get("archive", {}).get("enabled"))

    # ------------------------------------------------------------------ API de progresso
    def snapshot(self, rev: int | None = None) -> dict:
        """rev = última revisão já recebida pelo cliente: o resultado só é reenviado se mudou."""
        return {"status": self.status, "stage": self.stage, "done": self.done_sources, "total": len(self.sources),
                "elapsed": round(time.time() - self.started, 1), "rev": self.rev,
                "sources": [{"id": k, **v} for k, v in self.source_status.items()],
                "result": self.result if rev is None or rev != self.rev else None, "error": self.error}

    # ------------------------------------------------------------------ execução
    async def run(self):
        fetcher = Fetcher()
        pub = None
        try:
            self.stage = "carregando modelos"
            emb = await asyncio.to_thread(Embedder.get)
            self.clf = await asyncio.to_thread(Classifier, self.cfg, emb)
            self.fetcher = fetcher
            self.stage = "pesquisando fontes"
            t0 = time.time()
            # GDELT: uma consulta por país (limite de taxa da API), em paralelo e SEM bloquear as fontes;
            # seus itens entram numa fase complementar.
            groups = defaultdict(list)
            for s in self.sources:
                if any(c["type"] == "gdelt" for c in s.collectors):
                    groups[s.country].append(s)
            budget = [self.cfg.settings["collectors"]["gdelt"].get("max_queries_per_search", 8)]
            self._gdelt_tasks = {k: asyncio.create_task(self._gdelt(v, budget)) for k, v in groups.items()}
            pub = asyncio.create_task(self._publisher())
            await asyncio.gather(*(self._source_pipeline(s) for s in self.sources))
            self.timings["fontes"] = round(time.time() - t0, 1)
            if self._gdelt_tasks:
                self.stage = "complementando com GDELT"
                t1 = time.time()
                await self._gdelt_phase()
                self.timings["GDELT"] = round(time.time() - t1, 1)
            pub.cancel()
            self.stage = "deduplicando e ordenando"
            t2 = time.time()
            selected = await asyncio.to_thread(self._dedup_rank_select, list(self.items))
            self.timings["dedup+ranking"] = round(time.time() - t2, 1)
            self.stage = "verificando acesso às matérias"
            t5 = time.time()
            if await self._verify_access(selected):  # evidência nova pode trocar a cópia/ordem preferida
                selected = await asyncio.to_thread(self._dedup_rank_select, list(self.items))
            self.timings["acesso"] = round(time.time() - t5, 1)
            self.stage = "traduzindo títulos"
            t3 = time.time()
            await asyncio.to_thread(self._translate, [it for lst in selected.values() for it in lst])
            self.timings["tradução"] = round(time.time() - t3, 1)
            if self.cfg.settings["engine"]["validate_links"]:
                self.stage = "validando links"
                t4 = time.time()
                await self._validate_links(selected)
                self.timings["validação de links"] = round(time.time() - t4, 1)
            self.result = self._payload(selected, final=True)
            self.rev += 1
            self.status = "done"
            self.stage = "concluído"
        except asyncio.CancelledError:
            self.status, self.stage = "cancelled", "cancelada"
            raise
        except Exception as e:  # noqa: BLE001
            self.status, self.error = "error", f"{type(e).__name__}: {e}"
            raise
        finally:
            if pub:
                pub.cancel()
            for t in getattr(self, "_gdelt_tasks", {}).values():
                t.cancel()
            await fetcher.aclose()

    async def _publisher(self):
        """Publica resultados parciais (deduplicados, ordenados e, aos poucos, traduzidos) enquanto as demais
        fontes ainda são consultadas."""
        every = self.cfg.settings["engine"].get("publish_interval_seconds", 1.2)
        while True:
            await asyncio.sleep(every)
            if not self.dirty:
                continue
            self.dirty = False
            try:
                sel = await asyncio.to_thread(self._dedup_rank_select, list(self.items))
                todo = [it for lst in sel.values() for it in lst if it.source.lang != "pt" and not it.title_pt]
                if todo:
                    await asyncio.to_thread(self._translate, todo[:96])
                    if len(todo) > 96:
                        self.dirty = True
                self.result = self._payload(sel, final=False)
                self.rev += 1
            except Exception as e:  # noqa: BLE001  publicação parcial nunca derruba a pesquisa
                self.error_partial = str(e)[:200]

    # ------------------------------------------------------------------ por fonte (isolada)
    async def _source_pipeline(self, src: Source) -> None:
        st = {"name": src.name, "country": src.country, "state": "pesquisando", "collectors": {},
              "candidates": 0, "in_range": 0, "relevant": 0, "results": 0}
        self.source_status[src.id] = st
        try:
            items = await asyncio.wait_for(self._source_inner(src, st),
                                           self.cfg.settings["http"]["source_timeout_seconds"] + 180)
        except Exception as e:  # noqa: BLE001  isolamento de falhas por fonte
            st["error"] = f"{type(e).__name__}: {str(e)[:120]}"
            items = []
        self._add(src, items)
        self._set_state(src)
        self.done_sources += 1

    def _add(self, src: Source, items: list[Item]):
        if items:
            self.items.extend(items)
            self.source_status[src.id]["relevant"] += len(items)
            self.dirty = True

    def _set_state(self, src: Source):
        """Diferencia: operacional / parcial / sem notícias no período / sem cobertura para o período /
        bloqueada (robots.txt ou acesso negado) / temporariamente indisponível."""
        st = self.source_status[src.id]
        live = {k: v for k, v in st["collectors"].items() if not v.get("local") and not v.get("pending")}
        if any(v.get("type") != "gdelt" for v in live.values()):
            # GDELT é índice complementar: sua falha não rebaixa uma fonte que tem métodos próprios
            live = {k: v for k, v in live.items() if v.get("type") != "gdelt" or v.get("ok")}
        oks = [v for v in live.values() if v.get("ok")]
        fails = [v for v in live.values() if not v.get("ok")]
        if not live and st.get("error"):
            fails = [{"kind": "temporária"}]
        if not oks:
            kinds = {v.get("kind") for v in fails}
            site = st.get("site_access", {}).get("kind")
            state = "bloqueada" if (fails and kinds <= {"robots", "acesso"}) or site in ("robots", "acesso") else "temporária"
            if state == "temporária" and site == "ok" and all(v.get("type") == "gdelt" for v in live.values()):
                state = "sem método"  # site acessível, mas sem feed/sitemap/API/data verificável: só índice externo
        elif st["in_range"] == 0:
            reach = any(v.get("type") in LIVE_RANGE_TYPES or (v.get("oldest") and v["oldest"] <= self.date_to.isoformat())
                        for v in oks)
            state = "sem notícias" if reach else "sem cobertura"
        else:
            state = "parcial" if fails else "operacional"
        st["state"], st["label"] = state, STATE_LABELS[state]

    async def _source_inner(self, src: Source, st: dict) -> list[Item]:
        ctx = Ctx(self.cfg, self.fetcher, src, self.date_from, self.date_to, self.categories)
        cols = [c for c in src.collectors if c["type"] in PER_SOURCE
                and not (c["type"] == "google_news" and not self.cfg.settings["collectors"]["google_news"]["enabled"])]
        tmo = self.cfg.settings["http"]["source_timeout_seconds"]
        if any(c["type"] == "gdelt" for c in src.collectors) and self.cfg.settings["collectors"]["gdelt"]["enabled"]:
            st["collectors"]["gdelt"] = {"ok": False, "pending": True, "type": "gdelt"}

        names = Counter(c["type"] for c in cols)
        seen = Counter()

        def key(c):
            seen[c["type"]] += 1
            return c["type"] if names[c["type"]] == 1 else f'{c["type"]}#{seen[c["type"]]}'

        async def run_col(c, k):
            try:
                res = await asyncio.wait_for(PER_SOURCE[c["type"]](ctx, c), tmo)
                dates = [x.published for x in res if x.published and x.date_kind in PUBLICATION_KINDS]
                oldest = min(dates).astimezone(self.cfg.tz).date().isoformat() if dates else None
                st["collectors"][k] = {"ok": True, "items": len(res), "type": c["type"], "oldest": oldest}
                return res
            except Exception as e:  # noqa: BLE001
                to = isinstance(e, asyncio.TimeoutError)
                st["collectors"][k] = {"ok": False, "type": c["type"], "error": "tempo esgotado" if to else str(e)[:160],
                                       "kind": "temporária" if to else getattr(e, "kind", "temporária")}
                return []

        async def access():
            try:
                r = await self.fetcher.get(src.access_check, ttl=86400, max_bytes=65536, retries=0)
                st["site_access"] = {"status": r.status, "kind": "ok" if r.status == 200 else status_kind(r.status)}
            except FetchError as e:
                st["site_access"] = {"status": str(e)[:100], "kind": getattr(e, "kind", "temporária")}

        jobs = [run_col(c, key(c)) for c in cols] + ([access()] if src.access_check else [])
        cands = [c for lst in await asyncio.gather(*jobs) if lst for c in lst]
        if self.archive_on:
            arch = self._archive_cands(src)
            st["collectors"]["arquivo local"] = {"ok": True, "items": len(arch), "type": "archive", "local": True}
            cands += arch
        st["candidates"] = len(cands)
        if ctx.errors:
            st["warnings"] = list(dict.fromkeys(ctx.errors))[:3]
        if not cands:
            return []
        return await self._process(src, cands, st)

    async def _process(self, src: Source, cands: list[Candidate], st: dict) -> list[Item]:
        st["stage"] = "classificando"
        items = [it for it in self._merge(src, cands) if url_key(it.url) not in self.seen_keys[src.id]]
        for it in items:
            self.seen_keys[src.id].add(url_key(it.url))
        self._archive_items(src, items)
        ready, pending = self._pools(items)
        st["in_range"] += len(ready) + sum(1 for it in pending if it.date_kind in PUBLICATION_KINDS)
        ready, pending = await asyncio.to_thread(self._classify_pools, src, ready, pending)
        if pending:
            ready += await self._enrich(src, pending)
        st.pop("stage", None)
        return ready

    # ------------------------------------------------------------------ arquivo local
    def _archive_cands(self, src: Source) -> list[Candidate]:
        rows = self.store.archive_range(src.id, (self.date_from - timedelta(days=1)).isoformat(),
                                        (self.date_to + timedelta(days=1)).isoformat())
        return [Candidate(src.id, u, t, parse_dt(p), k, "arquivo") for u, t, p, k in rows]

    def _archive_items(self, src: Source, items: list[Item]):
        if not self.archive_on:
            return
        rows = []
        for it in items:
            if it.original and it.title and it.published and it.date_kind in PUBLICATION_KINDS and it.title_via != "arquivo":
                rows.append((url_key(it.url), it.url, src.id, it.title, it.published.isoformat(),
                             it.published.astimezone(self.cfg.tz).date().isoformat(), it.date_kind,
                             ",".join(sorted(it.vias))))
        if rows:
            self.store.archive_put(rows)

    # ------------------------------------------------------------------ fusão e resolução
    def _merge(self, src: Source, cands: list[Candidate]) -> list[Item]:
        by_key: dict[str, Item] = {}
        gn: list[Item] = []
        for c in cands:
            if c.original:
                host = c.url.split("/")[2] if c.url.count("/") >= 2 else ""
                if not src.owns_host(host) or self.clf.url_excluded(c.url, src):
                    continue
                it = Item.from_cand(c, src)
                k = url_key(it.url)
                if k in by_key:
                    by_key[k].absorb(it)
                else:
                    by_key[k] = it
            else:
                gn.append(Item.from_cand(c, src))
        originals = list(by_key.values())
        # Google News: une itens repetidos (mesmo título) e tenta resolver para a URL original
        seen: dict[str, Item] = {}
        for g in gn:
            k = fold(g.title)
            if k in seen:
                seen[k].absorb(g)
            else:
                seen[k] = g
        post: dict[str, list[int]] = defaultdict(list)
        toks = []
        for i, it in enumerate(originals):
            ts = key_tokens(it.title) if it.title else key_tokens(it.slug)
            toks.append(ts)
            for t in ts:
                post[t].append(i)
        out_gn = []
        for g in seen.values():
            gt = key_tokens(g.title)
            cnt = Counter(i for t in gt if len(post.get(t, ())) < 300 for i in post.get(t, ()))
            match = None
            for i, n in cnt.most_common(5):
                o, ot = originals[i], toks[i]
                inter = len(gt & ot)
                if o.title:
                    ok = jaccard(gt, ot) >= 0.7
                else:
                    ok = inter >= 3 and inter / max(1, min(len(gt), len(ot))) >= 0.75
                if ok:
                    match = o
                    break
            if match:
                if match.date_kind in ("url", "bucket") and g.published and match.published and \
                        match.published.astimezone(self.cfg.tz).date() == g.published.astimezone(self.cfg.tz).date():
                    match.published = g.published  # mesma data, horário mais preciso
                match.absorb(g)
            else:
                out_gn.append(g)
        return originals + out_gn

    def _in_range(self, it: Item) -> bool:
        if not it.published:
            return False
        if it.date_kind in ("url", "bucket"):
            d = it.published.astimezone(self.cfg.tz).date()
            return self.date_from <= d <= self.date_to
        local = it.published.astimezone(self.cfg.tz).date()
        return self.date_from <= local <= self.date_to

    def _junk(self, it: Item) -> bool:
        t = fold(it.title)
        if len(t.split()) < 4 or any(t.startswith(j) or t == j for j in JUNK_TITLES):
            return True
        if t in (fold(it.source.name), fold(it.source.site)):
            return True
        return self.clf.is_ad(it.title)

    def _pools(self, items: list[Item]) -> tuple[list[Item], list[Item]]:
        ready, pending = [], []
        tcount = Counter(fold(it.title) for it in items if it.title)
        for it in items:
            if it.title and (tcount[fold(it.title)] >= 3 or self._junk(it)):
                continue  # páginas de seção/listagem repetidas, anúncios, títulos inválidos
            if it.date_kind in PUBLICATION_KINDS:
                if not self._in_range(it):
                    continue
                (ready if it.title else pending).append(it)
            elif it.original and it.published:
                # data não é de publicação (lastmod/indexed/updated): só entra se verificada depois
                d = it.published.astimezone(self.cfg.tz).date()
                if (self.date_from - d).days <= 2 and (d - self.date_to).days <= 31:
                    pending.append(it)
        return ready, pending

    def _near(self, it: Item) -> int:
        """Prioridade para leitura de metadados: data de publicação já no período (url/bucket) ou
        lastmod/indexação dentro do período (+2 dias) — mais provável de ser publicação no intervalo."""
        if it.date_kind in PUBLICATION_KINDS:
            return 2
        if it.published:
            d = it.published.astimezone(self.cfg.tz).date()
            return 1 if self.date_from <= d <= self.date_to + timedelta(days=2) else 0
        return 0

    # ------------------------------------------------------------------ classificação
    def _classify_pools(self, src: Source, ready: list[Item], pending: list[Item]):
        cap = self.cfg.settings["engine"]["max_candidates_embed_per_source"]
        thr = self.cfg.settings["engine"]["min_category_score"]
        sel = set(self.categories)

        def prelex(it):
            t = fold(it.text)
            return sum(self.clf.lex[c].score(t)[0] for c in sel)

        # Economia de CPU: títulos reais (ready) até `cap`, priorizando aderência lexical e atualidade;
        # itens só com slug (pending) precisam de ao menos um termo temático e são limitados a 4x o
        # número de páginas que serão lidas.
        lex = {id(it): prelex(it) for it in ready + pending}
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        if len(ready) > cap:
            ready = sorted(ready, key=lambda it: (lex[id(it)] > 0, lex[id(it)], it.published or epoch),
                           reverse=True)[:cap]
        pcap = 4 * self.cfg.settings["collectors"]["metadata"]["max_pages_per_source"]
        pending = sorted((it for it in pending if lex[id(it)] >= 1.0),
                         key=lambda it: (self._near(it), lex[id(it)]), reverse=True)[:pcap]
        allc = ready + pending
        res = self.clf.classify([it.text for it in allc], [src] * len(allc))
        for it, r in zip(allc, res):
            it.cls = r
        ok = lambda it, m: (not it.cls["noise"] and it.cls["category"] in sel and it.cls["score"] >= thr - m)
        return [it for it in ready if ok(it, 0)], [it for it in pending if ok(it, 0.06)]

    async def _enrich(self, src: Source, pending: list[Item]) -> list[Item]:
        """Lê metadados (JSON-LD/OG) das páginas mais promissoras sem título ou sem data de publicação."""
        k = max(0, self.cfg.settings["collectors"]["metadata"]["max_pages_per_source"] - self.meta_used[src.id])
        top = sorted(pending, key=lambda it: (self._near(it), it.cls["score"]), reverse=True)[:k]
        self.meta_used[src.id] += len(top)
        metas = await asyncio.gather(*(fetch_meta(self.fetcher, it.url, src.meta_date_regex, tz=self.cfg.source_tz(src))
                                       for it in top))
        upd = []
        for it, m in zip(top, metas):
            if not m or m.get("error"):
                continue
            pub = parse_dt(m.get("published"))
            if m.get("title"):
                it.title, it.title_via = strip_source_suffix(m["title"], [src.name, src.site]), "meta"
                it.vias.add("meta")
            if pub:
                it.published, it.date_kind = pub, "published"
            it.link_status = "ok"
            if it.title and it.date_kind in PUBLICATION_KINDS and self._in_range(it) and not self._junk(it):
                upd.append(it)
        self.source_status[src.id]["in_range"] += len(upd)  # datas verificadas nas páginas
        if upd:
            res = await asyncio.to_thread(self.clf.classify, [it.title for it in upd], [src] * len(upd))
            thr = self.cfg.settings["engine"]["min_category_score"]
            for it, r in zip(upd, res):
                it.cls = r
            upd = [it for it in upd if not it.cls["noise"] and it.cls["category"] in self.categories
                   and it.cls["score"] >= thr]
        return upd

    # ------------------------------------------------------------------ acesso (paywall)
    @staticmethod
    def _is_free(it: Item) -> bool:
        return bool(it.access) and it.access["status"] == "gratuita"

    @staticmethod
    def _restricted(it: Item) -> bool:
        return bool(it.access) and it.access["status"] in RESTRICTED

    def _resolve_access(self, items: list[Item]):
        """Evidência da matéria guardada no SQLite (article_access) + padrão do veículo. Sem requisições."""
        todo = [it for it in items if it.access is None or it.access["basis"] != "matéria"]
        keys = {id(it): url_key(it.url) for it in todo if it.original and acc.needs_page(it.source.access)}
        got = self.store.access_get_many(list(set(keys.values()))) if keys else {}
        for it in todo:
            sig, ev, note = got.get(keys.get(id(it)), ("", "", ""))
            if not it.original:
                note = "link de índice externo; matéria não verificada"
            it.access = acc.resolve(it.source.access, sig, ev, note)

    def _prefer_free(self, kept: list[Item]):
        """Mesmo acontecimento entre veículos: a notícia que exige assinatura aponta a alternativa gratuita, e esta
        passa à frente quando a relevância é equivalente."""
        groups = defaultdict(list)
        for it in kept:
            it.free_alt = None
            if it.cluster_key:
                groups[it.cluster_key].append(it)
        for g in groups.values():
            free = [x for x in g if self._is_free(x)]
            if not free:
                continue
            best = max(free, key=lambda x: x.rel)
            for x in g:
                if self._restricted(x):
                    x.free_alt = {"url": best.url, "source": best.source.name, "title": best.title_pt or best.title}
                    if best.rel < x.rel and x.rel - best.rel <= FREE_EQUIV:
                        best.rel = x.rel + 1e-4

    async def _verify_access(self, selected: dict[str, list[Item]]) -> bool:
        """Lê (uma vez; cache no SQLite) a página das matérias exibidas de veículos não gratuitos ainda sem
        evidência própria. Respeita robots.txt; nunca contorna paywall/autenticação."""
        cfg = self.cfg.settings.get("access", {})
        per_src, total = cfg.get("verify_max_per_source", 40), cfg.get("verify_max", 300)
        cand = [it for lst in selected.values() for it in lst
                if it.original and acc.needs_page(it.source.access) and it.access and it.access["basis"] != "matéria"]
        known = self.store.access_get_many([url_key(it.url) for it in cand])
        n_src, todo = Counter(), []
        for it in cand:
            if url_key(it.url) in known or n_src[it.source.id] >= per_src or len(todo) >= total:
                continue
            n_src[it.source.id] += 1
            todo.append(it)
        if not todo:
            return False
        await asyncio.gather(*(fetch_meta(self.fetcher, it.url, it.source.meta_date_regex, need_access=True,
                                        tz=self.cfg.source_tz(it.source))
                               for it in todo), return_exceptions=True)
        for it in todo:
            it.access = None
        self._resolve_access(todo)
        return any(it.access["basis"] == "matéria" for it in todo)

    # ------------------------------------------------------------------ GDELT (global, complementar)
    async def _gdelt(self, srcs: list[Source], budget: list[int]) -> tuple[list[Candidate], str, str]:
        ctx = Ctx(self.cfg, self.fetcher, None, self.date_from, self.date_to, self.categories)
        tmo = self.cfg.settings["collectors"]["gdelt"].get("timeout_seconds", 120)
        try:
            res = await asyncio.wait_for(GLOBAL["gdelt"](ctx, srcs, budget), tmo)
            return res, "", "; ".join(ctx.notes)
        except Exception as e:  # noqa: BLE001
            to = isinstance(e, asyncio.TimeoutError)
            return [], ("tempo esgotado" if to else str(e)[:120]), ("temporária" if to else getattr(e, "kind", "temporária"))

    async def _gdelt_phase(self):
        async def country(cc: str, task):
            cands, err, info = await task
            for src in self.sources:
                if src.country != cc or "gdelt" not in self.source_status[src.id]["collectors"]:
                    continue
                st = self.source_status[src.id]
                mine = [c for c in cands if c.source_id == src.id]
                if err:
                    st["collectors"]["gdelt"] = {"ok": False, "type": "gdelt", "error": err, "kind": info}
                else:
                    st["collectors"]["gdelt"] = {"ok": True, "type": "gdelt", "items": len(mine),
                                                 **({"note": info} if info else {})}
                    st["candidates"] += len(mine)
                    if mine:
                        try:
                            self._add(src, await self._process(src, mine, st))
                        except Exception as e:  # noqa: BLE001
                            st["collectors"]["gdelt"]["note"] = f"falha ao processar: {str(e)[:80]}"
                self._set_state(src)

        await asyncio.gather(*(country(cc, t) for cc, t in self._gdelt_tasks.items()))

    # ------------------------------------------------------------------ dedup + ranking (sem truncamento)
    def _dedup_rank_select(self, items: list[Item]) -> dict[str, list[Item]]:
        with self._rank_lock:
            return self._dedup_rank_inner(items)

    def _dedup_rank_inner(self, items: list[Item]) -> dict[str, list[Item]]:
        out = {c: [] for c in self.categories}
        if not items:
            return out
        sel_countries = {s.country for s in self.sources}
        span = max(1.0, (self.date_to - self.date_from).days + 1.0)
        end = datetime.combine(self.date_to, datetime.max.time(), self.cfg.tz)
        # 1) mesma URL entre fontes/coletores
        uniq: dict[str, Item] = {}
        for it in items:
            k = url_key(it.url)
            if k in uniq:
                if uniq[k] is not it:
                    uniq[k].absorb(it)
            else:
                uniq[k] = it
        items = list(uniq.values())
        self._resolve_access(items)
        # 2) relevância + país do acontecimento
        for it in items:
            if it.event is None:
                it.event = self.clf.event_location(it.title, it.url, it.source)
            ev = set(it.event["codes"])
            geo = 1.0 if ev & sel_countries else (0.7 if not ev else 0.5)
            age_days = max(0.0, (end - it.published).total_seconds() / 86400) if it.published else span
            recency = 1 - min(1.0, age_days / span) * 0.5
            it.rel = (0.55 * it.cls["score"] + 0.15 * it.source.weight + 0.10 * self.clf.impact(it.title)
                      + 0.10 * geo + 0.10 * recency - 0.15 * self.clf.clickbait(it.title))
            if not it.original:
                it.rel -= 0.02  # leve preferência por links diretos
        items.sort(key=lambda x: x.rel, reverse=True)
        # 3) mesmo acontecimento (embeddings multilíngues, entre idiomas): mesma fonte => duplicata;
        #    fontes distintas => até 3 perspectivas, exceto cópias quase idênticas (agências)
        V = np.stack([it.cls["vec"] for it in items])
        kept, kept_idx, cluster_of, cluster_size, cluster_srcs = [], [], {}, Counter(), defaultdict(set)
        for i, it in enumerate(items):
            if kept_idx:
                sims = V[kept_idx] @ V[i]
                j = int(np.argmax(sims))
                s = float(sims[j])
                if s >= 0.80:
                    cid = cluster_of[kept_idx[j]]
                    if it.source.id in cluster_srcs[cid] or s >= 0.93 or cluster_size[cid] >= 3:
                        # cópia descartada: se a mantida exige assinatura e esta é gratuita com relevância
                        # equivalente (ou o usuário pediu só gratuitas), a gratuita fica no lugar
                        old = items[kept_idx[j]]
                        if (it.source.id not in cluster_srcs[cid] and self._is_free(it) and self._restricted(old)
                                and (self.free_only or old.rel - it.rel <= FREE_EQUIV)):
                            kept[j], kept_idx[j] = it, i
                            cluster_of[i] = cid
                            it.cluster = cid
                            cluster_srcs[cid].discard(old.source.id)
                            cluster_srcs[cid].add(it.source.id)
                        continue
                    cluster_of[i] = cid
                    cluster_size[cid] += 1
                    cluster_srcs[cid].add(it.source.id)
                    it.cluster = cid
                    kept.append(it)
                    kept_idx.append(i)
                    continue
            cluster_of[i] = i
            cluster_size[i] = 1
            cluster_srcs[i].add(it.source.id)
            it.cluster = i
            kept.append(it)
            kept_idx.append(i)
        cl_key = {i: url_key(items[i].url)[:16] for i in cluster_size}
        for it in kept:
            it.cluster_key = cl_key[it.cluster] if cluster_size[it.cluster] > 1 else ""
        self._prefer_free(kept)
        # 4) todas as notícias aprovadas, por categoria (sem limite). Ordem por relevância com leve
        #    penalidade à n-ésima notícia da mesma fonte (diversidade) ou por data de publicação.
        for it in kept:
            if it.cls["category"] in out:
                out[it.cls["category"]].append(it)
        pen = self.cfg.settings["engine"].get("source_diversity_penalty", 0.012)
        epoch = datetime.min.replace(tzinfo=timezone.utc)
        for c, lst in out.items():
            seen = Counter()
            for it in lst:  # já em ordem de relevância
                it.rank_score = it.rel - pen * seen[it.source.id]
                seen[it.source.id] += 1
            if self.sort == "date":
                lst.sort(key=lambda x: x.published or epoch, reverse=True)
            else:
                lst.sort(key=lambda x: x.rank_score, reverse=True)
        return out

    # ------------------------------------------------------------------ tradução
    def _translate(self, items: list[Item]):
        tr = Translator.get()
        by_lang = defaultdict(list)
        for it in items:
            if it.source.lang != "pt" and not it.title_pt:
                by_lang[it.source.lang].append(it)
        for lang, lst in by_lang.items():
            if not tr.available(lang):
                continue
            m = tr.translate(lang, [it.title for it in lst])
            for it in lst:
                it.title_pt = m.get(it.title, "")

    # ------------------------------------------------------------------ validação de links
    async def _validate_links(self, selected: dict[str, list[Item]]):
        eng = self.cfg.settings["engine"]
        external_only = eng.get("validate_links_scope", "external") == "external"
        todo = [it for lst in selected.values() for it in lst if it.original and not it.link_status
                and (not external_only or it.vias <= {"gdelt", "google_news"})]
        todo = todo[: eng["validate_links_max"]]
        sem = asyncio.Semaphore(16)

        async def check(it: Item):
            async with sem:
                try:
                    r = await self.fetcher.get(it.url, ttl=86400, max_bytes=65536, retries=0)
                    it.link_status = "ok" if r.status == 200 else ("quebrado" if r.status in (404, 410) else f"http {r.status}")
                except Blocked:
                    it.link_status = "não verificado (robots/política)"
                except FetchError:
                    it.link_status = "não verificado (rede)"

        await asyncio.gather(*(check(it) for it in todo))
        for c in selected:
            selected[c] = [it for it in selected[c] if it.link_status != "quebrado"]

    # ------------------------------------------------------------------ resposta
    def _payload(self, selected: dict[str, list[Item]], final: bool) -> dict:
        tz = self.cfg.tz
        names = self.cfg.geo["names"]
        cats, by_src, by_cat, by_sc, by_ev, by_acc = [], Counter(), Counter(), Counter(), Counter(), Counter()
        for cid in self.categories:
            rows = []
            for it in selected.get(cid, []):
                a = it.access or acc.resolve(it.source.access, "")
                if self.free_only and a["status"] != "gratuita":
                    continue
                ev = it.event or {"codes": [], "label": "nd", "basis": ""}
                rows.append({
                    "title": it.title_pt or it.title,
                    "title_original": it.title if it.title_pt else "",
                    "url": it.url,
                    "direct_link": it.original,
                    "source": it.source.name,
                    "source_id": it.source.id,
                    "source_country": it.source.country,      # país de origem do veículo
                    "event_countries": ev["codes"],           # país(es) do acontecimento
                    "event_label": ev["label"],               # country | intl | nd
                    "event_basis": ev["basis"],               # título | URL | seção do site
                    "published": it.published.astimezone(tz).isoformat() if it.published else None,
                    "date_kind": it.date_kind,
                    "relevance": round(it.rel, 3),
                    "rank": round(getattr(it, "rank_score", it.rel), 4),
                    "category_score": it.cls["score"],
                    "cluster": getattr(it, "cluster_key", ""),
                    "via": sorted(it.vias),
                    "link_status": it.link_status or ("google_news" if not it.original else ""),
                    "access": a["status"],                    # gratuita|cadastro|limitado|assinatura|indeterminado
                    "access_basis": a["basis"],               # matéria | veículo
                    "access_evidence": a["evidence"],
                    "free_alt": it.free_alt,
                })
                by_acc[a["status"]] += 1
                by_src[it.source.id] += 1
                by_cat[cid] += 1
                by_sc[it.source.country] += 1
                for c in (ev["codes"] if ev["label"] == "country" else []) or [ev["label"].upper()]:
                    by_ev[c] += 1
            cats.append({"id": cid, "name": self.cfg.categories[cid].name, "items": rows})
        for sid, st in self.source_status.items():
            st["results"] = by_src.get(sid, 0)
        return {"categories": cats, "final": final, "country_names": names,
                "stats": {"total": sum(by_cat.values()), "by_category": dict(by_cat), "by_source": dict(by_src),
                          "by_source_country": dict(by_sc), "by_event_country": dict(by_ev),
                          "by_access": dict(by_acc), "free_only": self.free_only,
                          "candidates": len(self.items), "elapsed": round(time.time() - self.started, 1),
                          "timings": self.timings}}
