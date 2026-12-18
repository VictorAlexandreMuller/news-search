"""Classificação semântica (embeddings x protótipos) + léxico ponderado; filtros de ruído,
publicidade e clickbait; detecção do país do acontecimento; escore de relevância."""
from __future__ import annotations

import math
import re

import numpy as np

from ..config import Config, Source
from urllib.parse import urlsplit

from ..textutil import Lexicon, fold, slug_text

IMPACT = Lexicon({"bilhao*": 1, "bilhoes": 1, "billion*": 1, "mil milhoes": 1, "milhoes": 0.4, "million*": 0.4,
                  "millones": 0.4, "trilh*": 1.2, "trillion*": 1.2, "recorde": 0.8, "record": 0.6, "historic*": 0.8,
                  "inedit*": 0.6, "aprova*": 0.6, "approv*": 0.6, "sanciona*": 0.8, "anuncia*": 0.4, "announce*": 0.4,
                  "acordo": 0.6, "agreement": 0.6, "acuerdo": 0.6, "deal": 0.5, "lei": 0.5, "law": 0.4, "ley": 0.5,
                  "global": 0.4, "mundial": 0.4, "nacional": 0.3, "governo": 0.4, "government": 0.4, "gobierno": 0.4,
                  "banco central": 0.6, "federal reserve": 0.6, "pib": 0.6, "gdp": 0.6, "primeir*": 0.3, "first": 0.3})


class Classifier:
    def __init__(self, cfg: Config, embedder):
        self.cfg = cfg
        self.emb = embedder
        self.cat_ids = list(cfg.categories)
        self.lex = {c: Lexicon(cat.keywords) for c, cat in cfg.categories.items()}
        self.neg = {c: Lexicon(cat.negative_terms) for c, cat in cfg.categories.items() if cat.negative_terms}
        self.noise_lex = Lexicon(cfg.noise.get("keywords", []))
        f = cfg.filters
        self.ads = [fold(p) for p in f.get("ad_title_patterns", [])]
        self.bait = [fold(p) for p in f.get("clickbait_patterns", [])]
        self.url_excl = [re.compile(p, re.I) for p in f.get("url_exclude_patterns", [])]
        self.proto = {c: embedder.embed(cat.prototypes) for c, cat in cfg.categories.items()}
        self.noise_proto = embedder.embed(cfg.noise.get("prototypes", []))
        self.geo = {code: Lexicon(terms) for code, terms in cfg.geo["terms"].items()}
        self.regions = Lexicon(cfg.geo["regions"])
        self.domestic = {k: set(v) for k, v in cfg.geo["domestic"].items()}
        self.international = set(cfg.geo["international"])
        self.gates = {c: cat.lexicon_gate for c, cat in cfg.categories.items() if cat.lexicon_gate}
        # editorias de interseção (ex.: Tecnologia e IA no RH): exigem um termo de CADA grupo no título
        self.gate_all = {c: (cat.gate_all, [Lexicon(g) for g in cat.gate_all.get("groups", [])])
                         for c, cat in cfg.categories.items() if cat.gate_all}

    # ---------------------------------------------------------------- filtros
    def url_excluded(self, url: str, src: Source) -> bool:
        return any(p.search(url) for p in self.url_excl) or any(p.search(url) for p in src.exclude_url_patterns)

    def is_ad(self, title: str) -> bool:
        t = fold(title)
        return any(p in t for p in self.ads)

    def clickbait(self, title: str) -> float:
        t = fold(title)
        s = 0.0
        if any(p in t for p in self.bait):
            s += 1
        if title.count("!") >= 2 or re.search(r"\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{6,}\b.*\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{6,}\b", title):
            s += 0.5
        if re.match(r"^\s*\d{1,2}\s+(maneiras|dicas|coisas|motivos|ways|things|tips|reasons|formas|consejos|cosas)\b", t):
            s += 0.5
        return min(s, 1.0)

    def event_countries(self, text: str) -> list[str]:
        t = fold(text)
        return [code for code, lx in self.geo.items() if lx.any(t)]

    def event_location(self, title: str, url: str, src: Source) -> dict:
        """País do ACONTECIMENTO (distinto do país do veículo), com a base da inferência:
        1) países/regiões citados no título; 2) na URL (slug); 3) seção nacional do site do veículo.
        Sem evidência suficiente => "nd" (Não identificado). 3+ países ou região/organismo multilateral => "intl"."""
        basis = "título"
        codes = self.event_countries(title)
        region = self.regions.any(fold(title))
        if not codes and not region:
            slug = slug_text(url)
            codes, region, basis = self.event_countries(slug), self.regions.any(fold(slug)), "URL"
        if not codes and not region:
            segs = {s.lower() for s in urlsplit(url).path.split("/")[:-1] if s}
            if segs & self.international:
                return {"codes": [], "label": "nd", "basis": ""}
            if segs & self.domestic.get(src.country, set()):
                return {"codes": [src.country], "label": "country", "basis": "seção do site"}
            return {"codes": [], "label": "nd", "basis": ""}
        if len(codes) >= 3 or region:
            return {"codes": codes, "label": "intl", "basis": basis}
        return {"codes": codes, "label": "country", "basis": basis}

    # ---------------------------------------------------------------- classificação
    def classify(self, texts: list[str], sources: list[Source]) -> list[dict]:
        if not texts:
            return []
        E = self.emb.embed(texts)
        sem = {c: (E @ P.T).max(axis=1) for c, P in self.proto.items()}
        noise_sem = (E @ self.noise_proto.T).max(axis=1) if len(self.noise_proto) else np.zeros(len(texts))
        out = []
        for i, (text, src) in enumerate(zip(texts, sources)):
            t = fold(text)
            scores, lexs = {}, {}
            for c in self.cat_ids:
                lx, _ = self.lex[c].score(t)
                lexs[c] = lx
                s_sem = min(max((float(sem[c][i]) - 0.18) / 0.42, 0.0), 1.0)
                s_lex = 1 - math.exp(-lx / 1.6)
                s = 0.6 * s_sem + 0.4 * s_lex + float(src.priors.get(c, 0.0))
                if c in self.neg and self.neg[c].any(t):
                    s *= 0.45
                g = self.gates.get(c)
                if g and lx < g.get("min", 1.0) and not src.priors.get(c):
                    s *= g.get("factor", 0.7)  # sem termo característico da categoria no título
                ga = self.gate_all.get(c)
                if ga:
                    if all(lx_g.any(t) for lx_g in ga[1]):
                        s += float(ga[0].get("bonus", 0.0))  # interseção confirmada: a editoria específica vence
                    elif not src.priors.get(c):
                        s *= float(ga[0].get("factor", 0.55))
                scores[c] = round(s, 4)
            best = max(scores, key=scores.get)
            best_sem = max(float(sem[c][i]) for c in self.cat_ids)
            noise = (float(noise_sem[i]) > best_sem + 0.04) or (self.noise_lex.any(t) and lexs[best] < 1.5)
            out.append({"scores": scores, "category": best, "score": scores[best], "noise": bool(noise),
                        "vec": E[i]})
        return out

    @staticmethod
    def impact(text: str) -> float:
        s, _ = IMPACT.score(fold(text))
        return 1 - math.exp(-s / 1.2)
