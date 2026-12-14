"""robots.txt conforme a RFC 9309 (Robots Exclusion Protocol).

- Grupos: linhas `user-agent` consecutivas abrem um grupo; grupos que citam o mesmo agente são combinados.
  Vale o grupo do nosso product token (comparação sem caixa); na falta dele, o grupo `*`; sem nenhum, tudo é
  permitido.
- Regras: `allow`/`disallow` com curingas `*` e `$`; vence a regra de caminho mais longo (em octetos) e, em
  empate, `allow`. `disallow` vazio não é regra. `/robots.txt` é sempre permitido. Lê ao menos 500 KiB.
- Estados de obtenção (§2.3.1): 2xx = regras; 4xx = "indisponível" (sem restrições); 5xx/rede = "inacessível"
  (proibição completa). 429 é tratado como inacessível (falha temporária), por cautela.
- Cache (§2.4): a cópia é reutilizada por até 24 h. Se o arquivo estiver inacessível, usa-se a última cópia
  obtida (até 30 dias); sem cópia, vale a proibição completa.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote, unquote, urlsplit

MAX_BYTES = 512 * 1024
FRESH_SECONDS = 86400
STALE_MAX_SECONDS = 30 * 86400


def _norm(path: str) -> str:
    # mesma codificação percentual para URL e regra (RFC 9309 §2.2.2)
    return quote(unquote(path), safe="/:@!$&'()*+,;=?~-._*")


@dataclass
class Rule:
    allow: bool
    path: str
    rx: re.Pattern = field(repr=False)

    @classmethod
    def make(cls, allow: bool, path: str) -> "Rule":
        p = _norm(path)
        end = p.endswith("$")
        core = p[:-1] if end else p
        rx = re.compile("".join(".*" if ch == "*" else re.escape(ch) for ch in core) + ("$" if end else ""))
        return cls(allow, p, rx)


class Robots:
    """Regras de um robots.txt já analisado."""

    def __init__(self, text: str = "", agent: str = ""):
        self.agent = agent.lower()
        groups: list[tuple[list[str], list[Rule]]] = []
        agents: list[str] = []
        rules: list[Rule] = []
        last_was_agent = False
        for raw in text[:MAX_BYTES].splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            k, v = (s.strip() for s in line.split(":", 1))
            k = k.lower()
            if k == "user-agent":
                if not last_was_agent and (agents or rules):
                    groups.append((agents, rules))
                    agents, rules = [], []
                agents.append(v.lower())
                last_was_agent = True
            elif k in ("allow", "disallow"):
                last_was_agent = False
                if agents and v:
                    rules.append(Rule.make(k == "allow", v))
            else:
                last_was_agent = False  # sitemap, crawl-delay etc. não encerram o grupo
        if agents or rules:
            groups.append((agents, rules))
        mine = [r for a, rs in groups if self.agent and self.agent in a for r in rs]
        if not mine and not any(self.agent and self.agent in a for a, _ in groups):
            mine = [r for a, rs in groups if "*" in a for r in rs]
        self.rules = mine

    def match(self, url: str) -> Rule | None:
        p = urlsplit(url)
        path = _norm((p.path or "/") + (f"?{p.query}" if p.query else ""))
        if path == "/robots.txt":
            return None
        best: Rule | None = None
        for r in self.rules:
            if r.rx.match(path):
                if best is None or len(r.path) > len(best.path) or (len(r.path) == len(best.path) and r.allow):
                    best = r
        return best

    def allowed(self, url: str) -> bool:
        r = self.match(url)
        return r is None or r.allow


@dataclass
class Verdict:
    allowed: bool
    state: str          # "regras" | "indisponível" | "inacessível" | "cópia anterior"
    rule: str = ""      # regra aplicada (ex.: "disallow /wp-json/")
    detail: str = ""


def evaluate(robots: Robots | None, state: str, url: str, detail: str = "") -> Verdict:
    if robots is None:  # inacessível e sem cópia anterior: proibição completa
        return Verdict(False, state, "", detail)
    r = robots.match(url)
    if r is None or r.allow:
        return Verdict(True, state, f"allow {r.path}" if r else "", detail)
    return Verdict(False, state, f"disallow {r.path}", detail)
