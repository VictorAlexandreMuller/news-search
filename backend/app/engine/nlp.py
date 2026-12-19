"""Modelos locais (CPU, sem PyTorch):
- Embeddings multilíngues: fastembed (ONNX) + paraphrase-multilingual-MiniLM-L12-v2 (~240 MB, ~10 ms/título).
- Tradução: CTranslate2 int8 + modelos Argos (en→pt-BR, es→pt) (~150 MB, ~0,1 s/título).
Ambos com cache em SQLite. Carregamento preguiçoso e thread-safe."""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

import numpy as np

from ..config import HOME, config_path, get_config
from ..store import get_store

_lock = threading.Lock()


class Embedder:
    _inst = None

    def __init__(self):
        from fastembed import TextEmbedding
        m = get_config().settings["models"]
        self.name = m["embedding"]
        self.model = TextEmbedding(self.name, cache_dir=str(HOME / m["embedding_cache_dir"]),
                                   threads=min(8, os.cpu_count() or 4))

    @classmethod
    def get(cls) -> "Embedder":
        with _lock:
            if cls._inst is None:
                cls._inst = Embedder()
            return cls._inst

    def embed(self, texts: list[str]) -> np.ndarray:
        """Vetores normalizados (L2). Usa cache persistente."""
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)
        store = get_store()
        uniq = list(dict.fromkeys(texts))
        cached = store.emb_get_many(self.name, uniq)
        todo = [t for t in uniq if t not in cached]
        if todo:
            vecs = np.array(list(self.model.embed(todo, batch_size=64)), dtype=np.float32)
            vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
            new = dict(zip(todo, vecs))
            store.emb_put_many(self.name, new)
            cached.update(new)
        return np.stack([cached[t] for t in texts])


class Translator:
    _inst = None

    def __init__(self):
        import ctranslate2
        import sentencepiece as spm
        m = get_config().settings["models"]
        root = HOME / m["translation_dir"]
        self.models = {}
        for lang, name in m["translation_pairs"].items():
            d = root / name / f"translate-{name}"
            if (d / "model").exists():
                self.models[lang] = (
                    ctranslate2.Translator(str(d / "model"), device="cpu", compute_type="int8", intra_threads=4),
                    # bytes: o sentencepiece não abre caminhos com acentos no Windows (ex.: C:\Users\João)
                    spm.SentencePieceProcessor(model_proto=(d / "sentencepiece.model").read_bytes()),
                )
        self._tlock = threading.Lock()
        import yaml
        gpath = config_path("glossary.yaml")
        g = yaml.safe_load(open(gpath, encoding="utf-8")) if gpath.exists() else {}
        self.glossary = {lang: sorted(((str(k), str(v)) for k, v in (terms or {}).items()), key=lambda kv: -len(kv[0]))
                         for lang, terms in (g or {}).items()}
        self.stats = {"protected": 0, "fallback": 0}

    @classmethod
    def get(cls) -> "Translator":
        with _lock:
            if cls._inst is None:
                cls._inst = Translator()
            return cls._inst

    def available(self, lang: str) -> bool:
        return lang in self.models

    @staticmethod
    def _post(src: str, out: str) -> str:
        out = out.replace("▁", " ")
        out = re.sub(r"\s+", " ", out).strip()
        out = re.sub(r"\s+([,.;:!?%])", r"\1", out)
        out = re.sub(r"([:;,])(?=[A-Za-zÀ-ÿ])", r"\1 ", out)
        if out.endswith(".") and not src.rstrip().endswith("."):
            out = out[:-1]
        # ajustes pt-PT -> pt-BR frequentes no modelo es->pt
        for a, b in ((r"\btaxas de juro\b", "taxas de juros"), (r"\bjuro\b", "juros"), (r"\bequipa\b", "equipe"),
                     (r"\bfacto\b", "fato"), (r"\bactual", "atual"), (r"\bdirecção\b", "direção"),
                     (r"\bdesporto\b", "esporte"), (r"\bautocarro\b", "ônibus"), (r"\bcomboio\b", "trem"),
                     (r"\becrã\b", "tela"), (r"\butilizador", "usuário"), (r"\bregisto\b", "registro")):
            out = re.sub(a, b, out)
        return out[:1].upper() + out[1:] if out else src

    @staticmethod
    def _prep(text: str, sp) -> str:
        """Títulos em Maiúsculas Iniciais (comuns em jornais dos EUA) confundem o modelo, que passa a
        traduzir nomes próprios ("Costco" -> "Custo"). Converte para caixa de frase só as palavras comuns
        (um único token no vocabulário do modelo); nomes raros e siglas permanecem como estão."""
        text = re.sub(r"^(Opinion|Opinión|Opinião)\s*\|\s*", r"\1: ", text)
        words = text.split()
        real = [w for w in words if not re.fullmatch(r"\[\d{1,2}\]", w)]
        caps = [w for w in real if w[:1].isupper()]
        if len(real) < 4 or len(caps) / len(real) < 0.6:
            return text
        out = []
        for i, w in enumerate(words):
            core = w.strip("\"'“”‘’()[]:,.;!?")
            starts = i == 0 or words[i - 1][-1:] in ".!?:|"
            if starts or not core or not core[0].isupper() or core.isupper() or not core.isalpha():
                out.append(w)
                continue
            pieces = sp.encode(core.lower(), out_type=str)
            out.append(w.replace(core, core.lower()) if len(pieces) == 1 else w)
        return " ".join(out)

    _PH = re.compile(r"\[(\d{1,2})\]")
    _EDGE = "\"'“”‘’()[]:,.;!?«»"

    def _rare(self, word: str, sp) -> bool:
        """Palavra ausente do vocabulário do modelo como peça inteira => provável nome próprio/marca."""
        low = word.lower()
        unk = sp.unk_id()
        if sp.piece_to_id("▁" + low) != unk or sp.piece_to_id("▁" + word) != unk:
            return False
        for suf in ("s", "es", "ed", "d", "ing", "ers", "er", "ly", "ies"):  # flexões de palavras comuns
            if low.endswith(suf) and len(low) - len(suf) >= 3:
                stem = low[: -len(suf)] + ("y" if suf == "ies" else "")
                if sp.piece_to_id("▁" + stem) != unk:
                    return False
        return True

    def _protect(self, lang: str, text: str, sp) -> tuple[str, list[str]]:
        """Substitui por marcadores [n] (copiados literalmente pelo modelo): termos do glossário (já na forma
        pt-BR), siglas, palavras com dígitos/& e sequências de nomes raros (fora do vocabulário do modelo)."""
        slots: list[str] = []

        def put(value: str) -> str:
            slots.append(value)
            return f" [{len(slots)}] "

        for term, target in self.glossary.get(lang, []):
            text = re.sub(r"(?<![\w.&])" + re.escape(term) + r"(?![\w&])", lambda m, t=target: put(t), text)
        words0 = [w for w in text.split() if not self._PH.fullmatch(w)]
        title_case = len(words0) >= 4 and sum(w[:1].isupper() for w in words0) / len(words0) >= 0.6
        out, run = [], []

        def flush():
            if run:
                out.append(put(" ".join(run)).strip())
                run.clear()

        prev = ""
        for w in text.split():
            start = not prev or prev[-1:] in ".!?:|"
            prev = w
            poss = ""
            for ap in ("’s", "'s"):
                if w.endswith(ap):
                    w, poss = w[: -len(ap)], ap
            core = w.strip(self._EDGE)
            if "(" in core and w.endswith(")"):
                core = core + ")"
            lead, trail = w[: w.find(core)] if core else w, w[w.find(core) + len(core):] if core else ""
            q = bool(core) and not self._PH.fullmatch(w) and (
                (any(ch.isdigit() for ch in core) and any(ch.isalpha() for ch in core)
                 and not re.fullmatch(r"\d+(st|nd|rd|th|s|a|o|º|ª)?(-\w+)?", core)) or "&" in core
                or (len(core) >= 2 and core.isupper() and core.replace(".", "").replace("-", "").isalpha())
                # nomes: em títulos com Maiúsculas Iniciais só palavras com maiúscula interna (PepsiCo);
                # em caixa de frase, palavra capitalizada no meio da frase e fora do vocabulário do modelo
                or (core.isalpha() and len(core) > 2 and core[0].isupper() and not poss and (
                    any(ch.isupper() for ch in core[1:]) if title_case else (not start and self._rare(core, sp)))))
            if q and not lead:
                run.append(core + poss)
                if trail:
                    flush()
                    out.append(trail)
            else:
                flush()
                out.append(w + poss)
        flush()
        return re.sub(r"\s+", " ", " ".join(out)).strip(), slots

    def _entities(self, lang: str, text: str, sp) -> list[tuple[str, str]]:
        """(forma original, forma esperada em pt) de siglas, termos com dígitos, nomes com maiúscula interna e
        termos do glossário presentes no título."""
        ents = []
        for term, target in self.glossary.get(lang, []):
            if re.search(r"(?<![\w.&])" + re.escape(term) + r"(?![\w&])", text):
                ents.append((term, target))
                text = text.replace(term, " ")
        for w in text.split():
            c = re.sub(r"[’']s$", "", w.strip(self._EDGE))
            if len(c) >= 2 and (c.isupper() and c.replace(".", "").isalpha()
                                or (any(x.isdigit() for x in c) and any(x.isalpha() for x in c)
                                    and not re.fullmatch(r"\d+(st|nd|rd|th|s|a|o|º|ª)?(-\w+)?", c))
                                or (c[0].isupper() and any(x.isupper() for x in c[1:]))):
                ents.append((c, c))
        return ents

    def _kept(self, lang: str, src: str, out: str, sp) -> bool:
        low = out.lower()
        return all(t.lower() in low or o.lower() in low for o, t in self._entities(lang, src, sp)
                   if not (o == t and o.isupper() and len(o) <= 3 and o.lower() in ("us", "it", "an", "as")))

    def _gloss_out(self, lang: str, src: str, out: str) -> str:
        """Siglas do glossário que o modelo manteve na forma original (ex.: HR, AI) -> forma pt-BR (RH, IA)."""
        for term, target in self.glossary.get(lang, []):
            if term != target and term.isupper() and re.search(r"(?<![\w.])" + re.escape(term) + r"(?![\w])", src):
                out = re.sub(r"(?<![\w.])" + re.escape(term) + r"(?![\w])", target, out)
        return out

    def _restore(self, out: str, slots: list[str]) -> str | None:
        found = [int(n) for n in self._PH.findall(out)]
        if sorted(found) != list(range(1, len(slots) + 1)):
            return None  # marcador perdido/duplicado: usa a tradução sem proteção
        return self._PH.sub(lambda m: slots[int(m.group(1)) - 1], out)

    def translate(self, lang: str, texts: list[str]) -> dict[str, str]:
        if lang not in self.models or not texts:
            return {}
        store = get_store()
        uniq = list(dict.fromkeys(texts))
        done = store.tr_get_many(lang, uniq)
        todo = [t for t in uniq if t not in done]
        if todo:
            tr, sp = self.models[lang]
            run = lambda xs: [sp.decode(r.hypotheses[0]).replace("▁", " ") for r in tr.translate_batch(
                [sp.encode(self._prep(x, sp), out_type=str) for x in xs], beam_size=4, max_decoding_length=160,
                max_batch_size=32)]
            with self._tlock:
                # 1) tradução direta (mais fluente); 2) só se ela perder/alterar nome, sigla ou termo do
                #    glossário, nova tradução com esses trechos protegidos por marcadores
                base = [self._gloss_out(lang, t, o) for t, o in zip(todo, run(todo))]
                need = [i for i, (t, o) in enumerate(zip(todo, base)) if not self._kept(lang, t, o, sp)]
                prot = {i: self._protect(lang, todo[i], sp) for i in need}
                prot = {i: v for i, v in prot.items() if v[1]}
                outs = dict(zip(prot, run([v[0] for v in prot.values()]))) if prot else {}
            new = {}
            for i, (s, b) in enumerate(zip(todo, base)):
                txt = b
                if i in outs:
                    r = self._restore(outs[i], prot[i][1])
                    if r is not None:
                        txt = r
                        self.stats["protected"] += 1
                    else:
                        self.stats["fallback"] += 1
                new[s] = self._post(s, txt)
            store.tr_put_many(lang, new)
            done.update(new)
        return done


def warmup():
    """Pré-carrega modelos (chamado em segundo plano no startup)."""
    try:
        Embedder.get().embed(["aquecimento do modelo"])
        Translator.get()
    except Exception as e:  # noqa: BLE001
        print("warmup falhou:", e)


def release() -> bool:
    """Tira os modelos da memória (aplicativo desktop ocioso). Voltam a carregar sozinhos na próxima pesquisa."""
    import gc
    with _lock:
        had = Embedder._inst is not None or Translator._inst is not None
        Embedder._inst = None
        Translator._inst = None
    if had:
        gc.collect()
    return had


def model_paths_ok() -> dict:
    m = get_config().settings["models"]
    root = Path(HOME / m["translation_dir"])
    return {lang: (root / n).exists() for lang, n in m["translation_pairs"].items()}
