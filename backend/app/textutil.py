"""Utilidades de texto, URL e datas. Todo conteúdo externo é tratado como dado não confiável:
apenas texto plano é extraído (HTML removido, tamanho limitado)."""
from __future__ import annotations

import html
import re
import unicodedata
from datetime import date, datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dateutil import parser as dtparser

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏ -‮﻿]")
TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ocid|cmpid|smid|ref|src|xtor|int_|at_|__twitter)", re.I)


def clean_text(s: str | None, max_len: int = 400) -> str:
    """Remove HTML, entidades, caracteres de controle; limita tamanho."""
    if not s:
        return ""
    s = html.unescape(html.unescape(str(s)))
    s = _TAG.sub(" ", s)
    s = _CTRL.sub("", s)
    s = _WS.sub(" ", s).strip()
    return s[:max_len]


def fold(s: str) -> str:
    """minúsculas sem acentos, para comparação."""
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def tokens(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(s))


STOP = set("a o as os de da do das dos e em no na nos nas um uma para por com que se ao the of and to in on for at by with is are be an la el los las del y en con por para se lo un una al es".split())


def key_tokens(s: str) -> set[str]:
    return {t for t in tokens(s) if t not in STOP and len(t) > 1}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def canonical_url(url: str) -> str:
    p = urlsplit(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=False) if not TRACKING.match(k)]
    path = re.sub(r"/amp/?$", "/", p.path) or "/"
    path = re.sub(r"\.amp(\.html)?$", r"\1", path)
    if len(path) > 1:
        path = path.rstrip("/")
    host = (p.hostname or "").lower()
    if host.startswith("amp."):
        host = host[4:]
    return urlunsplit(("https", host, path, urlencode(q), ""))


def url_key(url: str) -> str:
    """Chave de deduplicação: host sem www + path + query relevante."""
    c = canonical_url(url)
    p = urlsplit(c)
    return (p.hostname or "").removeprefix("www.") + p.path + ("?" + p.query if p.query else "")


def slug_text(url: str) -> str:
    """Texto derivado do slug da URL (só para pré-classificação; nunca exibido como título)."""
    path = urlsplit(url).path
    parts = [x for x in path.split("/") if x]
    best = ""
    for seg in parts:
        seg = re.sub(r"\.(s?html?|ghtml|php|aspx?)$", "", seg)
        if seg.count("-") >= 2 and len(seg) > len(best):
            best = seg
    best = re.sub(r"-?[0-9a-f]{12,}$", "", best)       # ids hexadecimais finais
    best = re.sub(r"(-\d{5,})+$", "", best)            # ids numéricos finais
    return best.replace("-", " ").strip()


URL_DATE = re.compile(r"/(20\d{2})[/-](0[1-9]|1[0-2])[/-](0[1-9]|[12]\d|3[01])(?:/|-|$)")
URL_DATE_COMPACT = re.compile(r"[/-](20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])[/-]")


def date_from_url(url: str) -> date | None:
    m = URL_DATE.search(url) or URL_DATE_COMPACT.search(url)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_dt(s: str | None, default_tz=timezone.utc) -> datetime | None:
    if not s:
        return None
    try:
        d = dtparser.parse(str(s).strip())
    except (ValueError, OverflowError, TypeError):
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=default_tz)
    if d.year < 1995 or d.year > 2100:
        return None
    return d.astimezone(timezone.utc)


def strip_source_suffix(title: str, names: list[str]) -> str:
    """Remove ' - Nome do Veículo' / ' | Veículo' no fim de títulos (Google News, og:title)."""
    t = title
    for _ in range(2):
        m = re.match(r"^(.*\S)\s+[-|–—:]\s+([^-|–—]{2,60})$", t)
        if not m:
            break
        tail = fold(m.group(2))
        if any(fold(n) in tail or tail in fold(n) for n in names if n) or re.search(r"\.(com|br|es|ao|org|net)\b", tail):
            t = m.group(1)
        else:
            break
    return t.strip()


class Lexicon:
    """Casa termos ponderados (sem acento, palavra inteira; sufixo * = prefixo)."""

    def __init__(self, terms: dict[str, float] | list[str]):
        if isinstance(terms, list):
            terms = {t: 1.0 for t in terms}
        self.items = []
        for term, w in terms.items():
            t = fold(str(term)).strip()
            if not t:
                continue
            pref = t.endswith("*")
            t = t.rstrip("*")
            pat = r"(?<![a-z0-9])" + re.escape(t) + (r"[a-z0-9]*" if pref else r"(?![a-z0-9])")
            self.items.append((re.compile(pat), float(w), t))

    def score(self, text_folded: str) -> tuple[float, list[str]]:
        total, hits = 0.0, []
        for rx, w, t in self.items:
            if rx.search(text_folded):
                total += w
                hits.append(t)
        return total, hits

    def any(self, text_folded: str) -> bool:
        return any(rx.search(text_folded) for rx, _, _ in self.items)
