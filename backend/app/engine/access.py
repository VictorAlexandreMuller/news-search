"""Restrição de acesso de cada notícia, só por metadados públicos (nunca contorna paywall nem autenticação).

Evidência da matéria (página lida com robots.txt respeitado, mesmo pedido que já obtém JSON-LD/OG):
  - `article:content_tier` / `content_tier` (free | metered | locked | registration…);
  - Schema.org `isAccessibleForFree` no objeto do artigo e em `hasPart` (marcação de paywall do Google), também
    como `<meta itemprop>`.
Sem marcação: só vale como "gratuita" se o veículo é gratuito ou declara que marca as matérias fechadas
(`access.marks_paywall` no cadastro). Página inacessível (403, CAPTCHA, robots, rede) NÃO é paywall: cai no
padrão do veículo; veículo híbrido/desconhecido sem evidência ⇒ indeterminado.
"""
from __future__ import annotations

import json
import re

ORDER = ["gratuita", "cadastro", "limitado", "assinatura", "indeterminado"]
LABELS = {
    "gratuita": "Gratuita",
    "cadastro": "Cadastro gratuito obrigatório",
    "limitado": "Acesso limitado ou parcial",
    "assinatura": "Assinatura paga obrigatória",
    "indeterminado": "Acesso indeterminado",
}
# barreira típica do veículo quando a matéria não é aberta (cadastro: `access.paywall`)
WALL = {"registration": "cadastro", "metered": "limitado", "hard": "assinatura"}

_LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
_TIER = {"free": "free", "open": "free", "metered": "metered", "limited": "metered", "locked": "locked",
         "premium": "locked", "paid": "locked", "subscriber": "locked", "subscription": "locked",
         "registration": "registration", "registered": "registration", "register": "registration",
         "login": "registration"}
_ARTICLE = {"newsarticle", "article", "reportagenewsarticle", "blogposting", "analysisnewsarticle",
            "opinionnewsarticle", "backgroundnewsarticle", "liveblogposting", "webpage"}


def _meta(html: str, name: str) -> str:
    n = re.escape(name)
    m = re.search(rf'<meta[^>]+(?:property|name|itemprop)=["\']{n}["\'][^>]*content=["\']([^"\']*)', html, re.I) \
        or re.search(rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name|itemprop)=["\']{n}["\']', html, re.I)
    return m.group(1).strip().lower() if m else ""


def _bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    return None


def _walk(o):
    if isinstance(o, list):
        for x in o:
            yield from _walk(x)
    elif isinstance(o, dict):
        yield o
        for k in ("@graph", "mainEntity", "mainEntityOfPage"):
            if isinstance(o.get(k), (list, dict)):
                yield from _walk(o[k])


def detect(html: str) -> tuple[str, str]:
    """→ (sinal, evidência). Sinais: free | metered | locked | registration | notfree (isAccessibleForFree=false
    sem o tipo de barreira) | nomarkup (página de artigo sem marcação de acesso) | "" (não é página de artigo:
    bloqueio de robôs, CAPTCHA, erro — nunca tratado como paywall)."""
    is_article = False
    free = None
    for block in _LD.findall(html)[:8]:
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for o in _walk(data):
            t = o.get("@type")
            types = {str(x).lower() for x in (t if isinstance(t, list) else [t])}
            if not types & _ARTICLE:
                continue
            is_article = is_article or bool(types - {"webpage"})
            b = _bool(o.get("isAccessibleForFree"))
            parts = o.get("hasPart")
            for p in (parts if isinstance(parts, list) else [parts] if isinstance(parts, dict) else []):
                if isinstance(p, dict) and _bool(p.get("isAccessibleForFree")) is False:
                    b = False
            if b is not None:
                free = b if free is None else (free and b)
    tier = _meta(html, "article:content_tier") or _meta(html, "content_tier") or _meta(html, "article:content-tier")
    if tier in _TIER:
        return _TIER[tier], f"content_tier={tier}"
    if free is None:
        mb = _bool(_meta(html, "isAccessibleForFree"))
        free = mb
    if free is True:
        return "free", "isAccessibleForFree=true"
    if free is False:
        return "notfree", "isAccessibleForFree=false"
    if is_article or _meta(html, "og:type") == "article":
        return "nomarkup", "página do artigo sem marcação de paywall"
    return "", ""


def resolve(policy: dict | None, signal: str, evidence: str = "", note: str = "") -> dict:
    """Decisão final: evidência da matéria primeiro; senão, padrão do veículo. `policy` = `access` do cadastro
    ({model: free|paid|hybrid, paywall: registration|metered|hard, marks_paywall: bool})."""
    p = policy or {}
    model, wall = p.get("model"), WALL.get(p.get("paywall", ""), "")
    by_page = {"free": "gratuita", "metered": "limitado", "locked": "assinatura", "registration": "cadastro"}
    if signal in by_page:
        return {"status": by_page[signal], "basis": "matéria", "evidence": evidence}
    if signal == "notfree":
        return {"status": wall or "limitado", "basis": "matéria", "evidence": evidence}
    if signal == "nomarkup" and (model == "free" or p.get("marks_paywall")):
        return {"status": "gratuita", "basis": "matéria", "evidence": evidence}
    why = note or ("matéria sem marcação de acesso" if signal == "nomarkup" else "matéria não verificada")
    if model == "free":
        return {"status": "gratuita", "basis": "veículo", "evidence": f"veículo gratuito; {why}"}
    if model == "paid" and wall:
        return {"status": wall, "basis": "veículo", "evidence": f"veículo com assinatura; {why}"}
    return {"status": "indeterminado", "basis": "veículo",
            "evidence": f"{'veículo híbrido' if model == 'hybrid' else 'veículo sem classificação'}; {why}"}


def needs_page(policy: dict | None) -> bool:
    """Vale ler a página? Veículos gratuitos não (padrão já é a resposta); os demais variam por matéria."""
    return (policy or {}).get("model") != "free"
