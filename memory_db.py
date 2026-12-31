import json
import math
import os
import sqlite3
import time
import requests
import config

class MemoryDB:
    def __init__(self, db_path=config.MEMORY_DB):
        self.db_path = db_path
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS facts (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                kind TEXT DEFAULT 'fact',
                updated_at REAL
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS corrections (
                wrong TEXT PRIMARY KEY,
                right TEXT NOT NULL,
                updated_at REAL
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT,
                text TEXT NOT NULL,
                embedding TEXT,
                ts REAL
            )
        """)
        self.conn.commit()
        self._embed_ok = None

    def _embed(self, text):
        if self._embed_ok is False:
            return None
        try:
            r = requests.post(
                config.OLLAMA_EMBED_URL,
                json={"model": config.EMBED_MODEL, "prompt": text[:1000]},
                timeout=4,
            )
            if r.status_code == 200:
                vec = r.json().get("embedding")
                if vec:
                    self._embed_ok = True
                    return vec
        except Exception:
            self._embed_ok = False
        return None

    @staticmethod
    def _cosine(a, b):
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
        return dot / (na * nb) if na and nb else 0.0

    def set_fact(self, key, value, kind="fact"):
        self.conn.execute(
            "INSERT OR REPLACE INTO facts (key, value, kind, updated_at) VALUES (?, ?, ?, ?)",
            (key.lower().strip(), str(value).strip(), kind, time.time()),
        )
        self.conn.commit()

    def forget(self, key):
        k = key.lower().strip()
        self.conn.execute("DELETE FROM facts WHERE key = ?", (k,))
        self.conn.execute("DELETE FROM corrections WHERE wrong = ?", (k,))
        self.conn.commit()

    def get_facts(self, kind=None):
        if kind:
            rows = self.conn.execute("SELECT key, value FROM facts WHERE kind = ?", (kind,)).fetchall()
        else:
            rows = self.conn.execute("SELECT key, value FROM facts").fetchall()
        return {k: v for k, v in rows}

    def add_correction(self, wrong, right):
        self.conn.execute(
            "INSERT OR REPLACE INTO corrections (wrong, right, updated_at) VALUES (?, ?, ?)",
            (wrong.lower().strip(), right.lower().strip(), time.time()),
        )
        self.conn.commit()

    def get_corrections(self):
        rows = self.conn.execute("SELECT wrong, right FROM corrections").fetchall()
        return {w: r for w, r in rows}

    def add_event(self, role, text):
        text = (text or "").strip()
        if not text:
            return
        vec = self._embed(text)
        self.conn.execute(
            "INSERT INTO events (role, text, embedding, ts) VALUES (?, ?, ?, ?)",
            (role, text, json.dumps(vec) if vec else None, time.time()),
        )
        self.conn.commit()

    def recent_history(self, limit=8):
        rows = self.conn.execute(
            "SELECT role, text FROM events WHERE role IN ('user','assistant') ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [{"role": r, "content": t} for r, t in reversed(rows)]

    def recall(self, query, limit=5):
        qvec = self._embed(query)
        rows = self.conn.execute(
            "SELECT role, text, embedding, ts FROM events ORDER BY id DESC LIMIT 200"
        ).fetchall()
        if qvec:
            scored = []
            for role, text, emb_s, ts in rows:
                if not emb_s:
                    continue
                try:
                    score = self._cosine(qvec, json.loads(emb_s))
                    scored.append((score, role, text))
                except Exception:
                    pass
            scored.sort(key=lambda x: x[0], reverse=True)
            return [f"{role}: {text}" for s, role, text in scored[:limit] if s > 0.35]
        # Keyword fallback if embedding model isn't pulled yet
        words = set(query.lower().split())
        hits = []
        for role, text, _, _ in rows:
            if words & set(text.lower().split()):
                hits.append(f"{role}: {text}")
            if len(hits) >= limit:
                break
        return hits

    def get_last_document(self):
        return self.get_facts().get("_last_document", "")

    def set_last_document(self, path):
        self.set_fact("_last_document", path, kind="system")
