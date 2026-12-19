"""Faxina do banco de cache: apaga só o que passou do prazo; histórico, cotações e a última pesquisa ficam."""
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from app.store import DAY, Store


class HousekeepingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "c.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def test_removes_only_expired(self):
        s = Store(self.path)
        now = time.time()
        old, new = now - 40 * DAY, now - 1 * DAY
        db = s._db
        db.execute("INSERT INTO http_cache VALUES ('a',200,'x',?,?), ('b',200,'x',?,?)", (b"1" * 10, old, b"2", new))
        db.execute("INSERT INTO page_meta VALUES ('a','{}',?), ('b','{}',?)", (old, new))
        db.execute("INSERT INTO article_access VALUES ('a','free','','',?), ('b','free','','',?)", (old, new))
        db.execute("INSERT INTO robots VALUES ('a',200,'',?), ('b',200,'',?)", (old, new))
        db.execute("INSERT INTO search VALUES ('s1','{}',?), ('s2','{}',?)", (old - DAY, old))  # s2 = a mais recente
        db.execute("INSERT INTO embedding VALUES ('e1',x'00',?), ('e2',x'00',?)", (now - 90 * DAY, new))
        db.execute("INSERT INTO article (url_key, url, source_id, title, first_seen, last_seen) VALUES ('k','u','s','t',?,?)", (old, old))
        db.execute("INSERT INTO fx VALUES ('USD','2020-01-01',5.0,'bcb')")
        db.execute("INSERT INTO translation VALUES ('t','x')")
        r = s.housekeeping(now=now)
        self.assertEqual(r["removed"], {"http_cache": 1, "page_meta": 1, "article_access": 1, "robots": 1,
                                        "search": 1, "embedding": 1})
        cnt = lambda t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: E731
        self.assertEqual([cnt(t) for t in ("article", "fx", "translation")], [1, 1, 1])
        self.assertEqual(db.execute("SELECT key FROM search").fetchall(), [("s2",)])
        s.close()

    def test_embedding_use_is_tracked(self):
        s = Store(self.path)
        s.emb_put_many("m", {"t": np.ones(3, dtype=np.float32)})
        s._db.execute("UPDATE embedding SET used_at = ?", (time.time() - 90 * DAY,))
        self.assertIn("t", s.emb_get_many("m", ["t"]))  # o uso renova a data
        self.assertEqual(s.housekeeping()["removed"]["embedding"], 0)
        s.close()

    def test_migration_from_old_schema(self):
        db = sqlite3.connect(self.path)
        db.execute("CREATE TABLE embedding (key TEXT PRIMARY KEY, vec BLOB)")
        db.execute("INSERT INTO embedding VALUES ('e', x'00')")
        db.execute("PRAGMA user_version = 2")
        db.commit()
        db.close()
        s = Store(self.path)
        used = s._db.execute("SELECT used_at FROM embedding").fetchone()[0]
        self.assertAlmostEqual(used, time.time(), delta=60)  # existentes contam como usados agora
        s.close()

    def test_vacuum_shrinks_file(self):
        s = Store(self.path)
        s._db.executemany("INSERT INTO http_cache VALUES (?,200,'x',?,0)", [(str(i), b"x" * 50_000) for i in range(200)])
        s._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        before = self.path.stat().st_size
        r = s.housekeeping(vacuum_min_bytes=1)
        self.assertTrue(r["vacuumed"])
        self.assertLess(self.path.stat().st_size, before / 4)
        s.close()


if __name__ == "__main__":
    unittest.main()
