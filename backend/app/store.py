"""Cache persistente em SQLite: respostas HTTP, traduções, embeddings e pesquisas."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

import numpy as np

from .config import HOME, get_config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS http_cache (url TEXT PRIMARY KEY, status INTEGER, ctype TEXT, body BLOB, fetched_at REAL);
CREATE TABLE IF NOT EXISTS translation (key TEXT PRIMARY KEY, text TEXT);
CREATE TABLE IF NOT EXISTS embedding (key TEXT PRIMARY KEY, vec BLOB);
CREATE TABLE IF NOT EXISTS search (key TEXT PRIMARY KEY, payload TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS page_meta (url TEXT PRIMARY KEY, payload TEXT, fetched_at REAL);
CREATE TABLE IF NOT EXISTS article (url_key TEXT PRIMARY KEY, url TEXT, source_id TEXT, title TEXT, published TEXT,
  pub_day TEXT, date_kind TEXT, via TEXT, first_seen REAL, last_seen REAL);
CREATE INDEX IF NOT EXISTS article_src_day ON article(source_id, pub_day);
CREATE TABLE IF NOT EXISTS robots (origin TEXT PRIMARY KEY, status INTEGER, body TEXT, fetched_at REAL);
CREATE TABLE IF NOT EXISTS fx (code TEXT, day TEXT, value REAL, source TEXT, PRIMARY KEY (code, day));
CREATE TABLE IF NOT EXISTS article_access (url_key TEXT PRIMARY KEY, signal TEXT, evidence TEXT, note TEXT,
  checked_at REAL);
"""

# Migrações: acrescente ao fim (nunca altere as já publicadas). Ex.: "ALTER TABLE article ADD COLUMN x TEXT"
_MIGRATIONS: list[str] = [
    # 1: origem = país cadastrado do veículo; resultados em cache anteriores à regra são descartados (o arquivo
    #    `article` é preservado e tem a fonte corrigida por `archive_reassign` na inicialização)
    "DELETE FROM search",
    # 2: indicador de acesso (gratuita/cadastro/limitado/assinatura/indeterminado) em cada notícia; resultados em
    #    cache anteriores não o têm
    "DELETE FROM search",
]


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(_SCHEMA)
        self._lock = threading.Lock()
        self._migrate()

    def _migrate(self):
        """Migrações de versão (PRAGMA user_version), cada uma atômica. Falha impede a inicialização: o atualizador
        então restaura o backup do banco e a versão anterior."""
        v = self._db.execute("PRAGMA user_version").fetchone()[0]
        for n, sql in enumerate(_MIGRATIONS[v:], v + 1):
            self._db.execute("BEGIN")
            try:
                for stmt in filter(str.strip, sql.split(";")):
                    self._db.execute(stmt)
                self._db.execute(f"PRAGMA user_version = {n}")
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def close(self):
        with self._lock:
            self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self._db.close()

    def _q(self, sql, args=()):
        with self._lock:
            return self._db.execute(sql, args).fetchone()

    def _x(self, sql, args=()):
        with self._lock:
            self._db.execute(sql, args)

    def _xm(self, sql, rows):
        with self._lock:
            self._db.executemany(sql, rows)

    # HTTP
    def http_get(self, url: str, ttl: float):
        row = self._q("SELECT status, ctype, body, fetched_at FROM http_cache WHERE url=?", (url,))
        if row and time.time() - row[3] < ttl:
            return row[0], row[1], row[2]
        return None

    def http_put(self, url: str, status: int, ctype: str, body: bytes):
        self._x("INSERT OR REPLACE INTO http_cache VALUES (?,?,?,?,?)", (url, status, ctype, body, time.time()))

    # câmbio (valor em BRL de 1 unidade da moeda, por data oficial da cotação)
    def fx_put(self, code: str, day: str, value: float, source: str):
        self._x("INSERT OR REPLACE INTO fx VALUES (?,?,?,?)", (code, day, value, source))

    def fx_prev(self, code: str, day: str):
        return self._q("SELECT day, value FROM fx WHERE code=? AND day<? ORDER BY day DESC LIMIT 1", (code, day))

    # robots.txt (última cópia obtida por origem)
    def robots_get(self, origin: str):
        return self._q("SELECT status, body, fetched_at FROM robots WHERE origin=?", (origin,))

    def robots_put(self, origin: str, status: int, body: str):
        self._x("INSERT OR REPLACE INTO robots VALUES (?,?,?,?)", (origin, status, body, time.time()))

    # Arquivo local de artigos (histórico próprio, construído a cada pesquisa/coleta incremental)
    def archive_put(self, rows: list[tuple]):
        """rows: (url_key, url, source_id, title, published_iso, pub_day, date_kind, via). Data 'published'
        prevalece sobre data de URL/sitemap diário."""
        now = time.time()
        self._xm("""INSERT INTO article VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(url_key) DO UPDATE SET
                    last_seen=excluded.last_seen,
                    title=CASE WHEN excluded.date_kind='published' OR article.date_kind!='published'
                               THEN excluded.title ELSE article.title END,
                    published=CASE WHEN article.date_kind!='published' THEN excluded.published ELSE article.published END,
                    pub_day=CASE WHEN article.date_kind!='published' THEN excluded.pub_day ELSE article.pub_day END,
                    date_kind=CASE WHEN article.date_kind!='published' THEN excluded.date_kind ELSE article.date_kind END""",
                 [r + (now, now) for r in rows])

    def archive_reassign(self, owner_of) -> int:
        """Corrige `source_id` de artigos cujo link pertence, pelo cadastro de domínios, a outro veículo. Título,
        datas, link e demais campos ficam intactos. `owner_of(url)` → id da fonte ou None (mantém)."""
        with self._lock:
            rows = self._db.execute("SELECT url_key, url, source_id FROM article").fetchall()
        fix = [(sid, k) for k, u, cur in rows if (sid := owner_of(u)) and sid != cur]
        if fix:
            self._xm("UPDATE article SET source_id=? WHERE url_key=?", fix)
        return len(fix)

    def archive_range(self, source_id: str, day_from: str, day_to: str) -> list[tuple]:
        with self._lock:
            return self._db.execute("SELECT url, title, published, date_kind FROM article WHERE source_id=? AND "
                                    "pub_day BETWEEN ? AND ?", (source_id, day_from, day_to)).fetchall()

    def archive_stats(self) -> list[tuple]:
        with self._lock:
            return self._db.execute("SELECT source_id, COUNT(*), MIN(pub_day), MAX(pub_day) FROM article "
                                    "GROUP BY source_id ORDER BY source_id").fetchall()

    # Acesso por matéria: sinal público lido da página (ver engine/access.py). Sinal vazio = página não lida ou
    # sem dados de artigo (403, CAPTCHA, robots): reaproveitado por menos tempo, nunca tratado como paywall.
    def access_put(self, key: str, signal: str, evidence: str, note: str = ""):
        self._x("INSERT OR REPLACE INTO article_access VALUES (?,?,?,?,?)", (key, signal, evidence, note, time.time()))

    def access_get_many(self, keys: list[str], ttl: float = 30 * 86400, ttl_fail: float = 3 * 86400) -> dict:
        out, now = {}, time.time()
        with self._lock:
            for i in range(0, len(keys), 500):
                part = keys[i:i + 500]
                q = "SELECT url_key, signal, evidence, note, checked_at FROM article_access WHERE url_key IN (%s)"
                for k, sig, ev, note, at in self._db.execute(q % ",".join("?" * len(part)), part):
                    if now - at < (ttl if sig else ttl_fail):
                        out[k] = (sig, ev, note)
        return out

    # Metadados de página (JSON-LD/OG)
    def meta_get(self, url: str, ttl: float = 30 * 86400):
        row = self._q("SELECT payload, fetched_at FROM page_meta WHERE url=?", (url,))
        if row and time.time() - row[1] < ttl:
            return json.loads(row[0])
        return None

    def meta_put(self, url: str, payload: dict):
        self._x("INSERT OR REPLACE INTO page_meta VALUES (?,?,?)", (url, json.dumps(payload), time.time()))

    # Tradução
    @staticmethod
    def _k(*parts: str) -> str:
        return hashlib.sha1("\x1f".join(parts).encode()).hexdigest()

    def tr_get_many(self, lang: str, texts: list[str]) -> dict[str, str]:
        out = {}
        for t in texts:
            row = self._q("SELECT text FROM translation WHERE key=?", (self._k(lang, t),))
            if row:
                out[t] = row[0]
        return out

    def tr_put_many(self, lang: str, pairs: dict[str, str]):
        self._xm("INSERT OR REPLACE INTO translation VALUES (?,?)", [(self._k(lang, s), d) for s, d in pairs.items()])

    # Embeddings
    def emb_get_many(self, model: str, texts: list[str]) -> dict[str, np.ndarray]:
        out = {}
        for t in texts:
            row = self._q("SELECT vec FROM embedding WHERE key=?", (self._k(model, t),))
            if row:
                out[t] = np.frombuffer(row[0], dtype=np.float32)
        return out

    def emb_put_many(self, model: str, pairs: dict[str, np.ndarray]):
        self._xm("INSERT OR REPLACE INTO embedding VALUES (?,?)",
                 [(self._k(model, t), v.astype(np.float32).tobytes()) for t, v in pairs.items()])

    # Pesquisas
    def search_get(self, key: str, ttl: float):
        row = self._q("SELECT payload, created_at FROM search WHERE key=?", (key,))
        if row and time.time() - row[1] < ttl:
            return json.loads(row[0])
        return None

    def search_last(self):
        """Pesquisa concluída mais recente (manchetes do widget e "Notícias da última pesquisa")."""
        row = self._q("SELECT payload, created_at FROM search ORDER BY created_at DESC LIMIT 1")
        return (json.loads(row[0]), row[1]) if row else (None, None)

    def search_put(self, key: str, payload: dict):
        self._x("INSERT OR REPLACE INTO search VALUES (?,?,?)", (key, json.dumps(payload, ensure_ascii=False), time.time()))


_store: Store | None = None


def get_store() -> Store:
    global _store
    if _store is None:
        _store = Store(HOME / get_config().settings["cache"]["path"])
    return _store


def reset_store() -> None:
    """Fecha o banco; a próxima chamada a get_store() reabre (importação de histórico no aplicativo desktop)."""
    global _store
    if _store is not None:
        try:
            _store.close()
        except Exception:  # noqa: BLE001
            pass
        _store = None
