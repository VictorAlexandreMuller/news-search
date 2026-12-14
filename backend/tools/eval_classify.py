"""Avalia a classificação contra tests/gold_classify.yaml (títulos reais rotulados manualmente).

Uso (em backend/): python -m tools.eval_classify [-v]
Mostra acurácia geral e por categoria esperada; -v lista os erros."""
import sys
from collections import Counter

import yaml

from app.config import BASE_DIR, get_config
from app.engine.classify import Classifier
from app.engine.nlp import Embedder


def main():
    cfg = get_config()
    gold = yaml.safe_load(open(BASE_DIR / "tests" / "gold_classify.yaml", encoding="utf-8"))
    clf = Classifier(cfg, Embedder.get())
    thr = cfg.settings["engine"]["min_category_score"]
    res = clf.classify([g["title"] for g in gold], [cfg.sources[g["source"]] for g in gold])
    ok, tot, errs = Counter(), Counter(), []
    for g, r in zip(gold, res):
        pred = "none" if r["noise"] or r["score"] < thr or clf.is_ad(g["title"]) else r["category"]
        key = g["accept"][0]
        tot[key] += 1
        if pred in g["accept"]:
            ok[key] += 1
        else:
            errs.append(f"  esperado {'/'.join(g['accept']):<22} obtido {pred:<12} {r['score']:.2f}  {g['title'][:90]}")
    n = sum(tot.values())
    print(f"acurácia: {sum(ok.values())}/{n} = {sum(ok.values()) / n:.1%}")
    for k in tot:
        print(f"  {k:<12} {ok[k]}/{tot[k]}")
    if "-v" in sys.argv:
        print("\n".join(errs))


if __name__ == "__main__":
    main()
