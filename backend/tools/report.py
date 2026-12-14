"""Gera o relatório Markdown a partir de docs/validacao.json (saída de tools.validate).

Uso: python -m tools.report ../docs/validacao.json [--before ../docs/validacao_v1.json] > ../docs/RELATORIO_VALIDACAO.md
"""
import json
import sys
from collections import defaultdict

from app.config import get_config

CATS = ["corporativo", "rh", "economia", "positivas", "politica"]


def links(r):
    ls = r["link_status"]
    ok = ls.get("ok", 0)
    return ok, sum(v for s, v in ls.items() if s != "ok")


def main():
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    before = json.load(open(sys.argv[sys.argv.index("--before") + 1], encoding="utf-8")) if "--before" in sys.argv else {}
    cfg = get_config()
    print("# Relatório de validação — testes reais (etapa 2: refinamento)\n")
    print("Gerado por `tools/validate.py` + `tools/report.py` a partir de pesquisas reais (sem dados simulados). "
          "Janelas: recente = 08–14/12/2026; histórica = 07–09/11/2026. Nesta bateria **todos** os links exibidos "
          "são verificados (na interface, só os vindos de índices externos).\n")
    if before:
        print("## Antes × depois\n")
        print("Antes = etapa 1 (limite de 40 notícias por categoria, 35% por fonte). Depois = sem truncamento.\n")
        print("| Pesquisa | Total antes | Total depois | Fontes com resultado antes | depois | Fora do intervalo (antes/depois) | Dup. URL (antes/depois) | Tempo antes | depois |")
        print("|---|---|---|---|---|---|---|---|---|")
        for k, r in d.items():
            b = before.get(k)
            if not b:
                continue
            print(f"| {k} | {b['total']} | {r['total']} | {len(b['per_source'])} | {len(r['per_source'])} | "
                  f"{len(b['out_of_range'])}/{len(r['out_of_range'])} | {b['dup_urls']}/{r['dup_urls']} | "
                  f"{b['elapsed']:.0f}s | {r['elapsed']:.0f}s |")
        print()
    print("## Resultados por pesquisa\n")
    print("| Pesquisa | Corp. | RH | Econ. | Posit. | Pol. | Total | Fora do intervalo | Dup. URL | Dup. semântica entre veículos (≥0,93) | Acontecimentos com 2–3 veículos | Contadores consistentes | País identificado | Links OK | Links 403/não verif. | Tempo |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for k, r in d.items():
        pc = r["per_category"]
        ok, other = links(r)
        loc = r.get("event_location", {})
        ident = r["total"] - loc.get("nd", 0)
        dd = r.get("dedup", {})
        cons = r.get("consistency", {})
        print(f"| {k} | " + " | ".join(str(pc.get(c, 0)) for c in CATS)
              + f" | {r['total']} | {len(r['out_of_range'])} | {r['dup_urls']} | {dd.get('near_identical_pairs', '—')} | "
              f"{dd.get('multi_source_events', '—')} | {'sim' if cons.get('ok') else 'NÃO: ' + '; '.join(cons.get('errors', []))} | "
              f"{ident}/{r['total']} ({100 * ident / max(1, r['total']):.0f}%) | {ok} | {other} | {r['elapsed']:.0f}s |")
    print("\n## Estado das fontes\n")
    print("Estados: **operacional** (todos os métodos próprios responderam); **parcial** (parte falhou); **sem notícias** "
          "(consultada com sucesso, nada publicado/relevante no período); **sem cobertura** (consultada, mas os métodos "
          "disponíveis — feeds/news sitemaps — não alcançam o período); **bloqueada** (robots.txt ou 401/403/WAF do "
          "veículo); **temporária** (5xx, tempo esgotado, limite de taxa); **sem método** (site acessível, mas sem "
          "feed/sitemap/API/data verificável; depende só de índice externo). A falha da GDELT (índice complementar) "
          "não rebaixa fontes que têm métodos próprios.\n")
    print("| País | Fonte | Estado 7d | Candidatos → no período → relevantes → exibidos (7d) | Estado histórico | Exibidos hist. | Métodos (itens ou erro, 7d) |")
    print("|---|---|---|---|---|---|---|")
    by = defaultdict(dict)
    for k, r in d.items():
        cc, w = k.split(":")
        if cc == "ALL":
            continue
        for sid, s in r["sources"].items():
            by[sid][w] = s
    tally = defaultdict(lambda: defaultdict(int))
    for sid, src in cfg.sources.items():
        rec, hist = by[sid].get("recente_7d", {}), by[sid].get("historico_3d", {})
        tally["recente_7d"][rec.get("state", "—")] += 1
        tally["historico_3d"][hist.get("state", "—")] += 1
        cols = "; ".join(f"{k}: {v}" for k, v in rec.get("collectors", {}).items() if k != "arquivo local") \
            or rec.get("error", "")
        funnel = f"{rec.get('candidates', 0)} → {rec.get('in_range', 0)} → {rec.get('relevant', 0)} → {rec.get('items', 0)}"
        print(f"| {src.country} | {src.name} | {rec.get('state', '—')} | {funnel} | {hist.get('state', '—')} | "
              f"{hist.get('items', 0)} | {cols[:220]} |")
    print("\nResumo:", " · ".join(f"{w}: " + ", ".join(f"{s} {n}" for s, n in sorted(t.items())) for w, t in tally.items()))
    print("\n## Localização do acontecimento\n")
    for k, r in d.items():
        if k.endswith("recente_7d"):
            print(f"- **{k}**: {r.get('event_location')} · base: {r.get('event_basis')}")
    allk = next((k for k in d if k.startswith("ALL")), None)
    if allk:
        print("\nExemplos (pesquisa com os 4 países):\n")
        for t, s, lab, ccs, basis in d[allk].get("event_samples", [])[:8]:
            print(f"- {t} ({s}) → {lab} {','.join(ccs)} [{basis}]")
    print("\n## Deduplicação semântica entre veículos\n")
    for k, r in d.items():
        dd = r.get("dedup", {})
        if dd.get("multi_source_examples"):
            print(f"**{k}** — acontecimentos mantidos com mais de um veículo (perspectivas): {dd['multi_source_events']}; "
                  f"pares quase idênticos entre veículos que escaparam: {dd['near_identical_pairs']}")
            for grp in dd["multi_source_examples"][:2]:
                print("  - " + " ‖ ".join(grp))
            for p in dd.get("examples", [])[:2]:
                print(f"  - escapou ({p[0]}): {p[1]} ({p[2]}) ‖ {p[3]} ({p[4]})")
    print("\n## Amostras\n")
    for k, r in d.items():
        if k.endswith("recente_7d") and not k.startswith("ALL"):
            print(f"### {k.split(':')[0]} — 7 dias\n")
            for c in CATS:
                tops = r["top"].get(c, [])[:3]
                if tops:
                    print(f"- **{c}**: " + " · ".join(f"{t} ({s}, {p})" for t, s, p in tops))
            if r["translation_samples"]:
                print("\nTradução (original → pt-BR):\n")
                for a, b in r["translation_samples"][:4]:
                    print(f"- {a} → {b}")
            print()
    print(EXTERNAL)


EXTERNAL = """## Histórico: alternativas externas avaliadas (nenhuma contratada)

| Opção | O que acrescentaria | Limitações | Custo |
|---|---|---|---|
| NYT Archive API (developer.nytimes.com) | Todos os títulos/URLs/datas do NYT por mês, desde 1851 | Exige chave (cadastro); termos de uso não comercial; só NYT | Gratuita |
| GDELT GKG / Web NGrams (arquivos em lote) | Histórico mundial de ~2015 em diante, sem o limite de taxa da API DOC | GKG não traz título (só URL e entidades), arquivos de 15 min somam GBs/dia; NGrams traz trechos, não títulos | Gratuito (custo é armazenamento/CPU local) |
| GDELT no Google BigQuery | Consultas SQL sobre o histórico GDELT | Exige conta Google Cloud; mesmas lacunas de título | Cota gratuita mensal de consultas; acima dela, pago |
| Common Crawl CC-NEWS | Páginas de notícias rastreadas desde 2016, com HTML (título e data extraíveis) | Arquivos WARC de ~1 GB, cobertura irregular por veículo; processamento pesado | Gratuito |
| APIs comerciais de notícias (ex.: NewsAPI.ai/Event Registry, NewsAPI.org, Mediastack) | Busca histórica multi-veículo pronta, com filtros de data/fonte | Planos gratuitos com histórico curto (dias/semanas) e uso não comercial; histórico longo só pago | Pagas (planos mensais; preços a confirmar com cada fornecedor) |

Testados e não adotados: Wayback CDX (503/tempo esgotado, sem títulos) e sitemaps mensais do NYT (sem título; páginas
403 a robôs). Recomendação técnica sem custo: manter a **coleta incremental** (`collect.ps1` agendado), que constrói
o histórico próprio a partir de hoje para todas as fontes, inclusive as espanholas.
"""


if __name__ == "__main__":
    main()
