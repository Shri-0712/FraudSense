"""Hybrid retrieval: dense vectors + BM25, reciprocal-rank fusion, cross-encoder re-ranking."""
from __future__ import annotations

import math
import re
import threading
from collections import Counter

import numpy as np

from .knowledge import Doc

EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

STOP = set("""a an the of to in on for and or is are was were be been it this that these those what which who whom how why when
where do does did can could should would will shall may might must i we you he she they me my our your their its as at by with from
about into than then there here so if not no any some all more most such only also just please tell explain show give""".split())

# Domain glossary used for query expansion (acronyms <-> full forms, analyst wording <-> policy wording)
GLOSSARY = {
    "fmr": "fraud monitoring return", "cpfir": "central payments fraud information registry", "lea": "law enforcement agencies police",
    "ews": "early warning signals", "rfa": "red flagged account", "scbmf": "special committee board monitoring frauds",
    "scn": "show cause notice", "cfr": "central fraud registry", "crilc": "central repository large credits",
    "mule": "money mule accounts", "police": "law enforcement agencies", "cbi": "central bureau investigation law enforcement",
    "sfio": "serious fraud investigation office", "deadline": "timeline days", "timeline": "days deadline",
    "report": "reporting", "held": "hold review", "flagged": "red flagged hold", "release": "supervisor approval release",
    "auc": "roc-auc pr-auc accuracy", "accuracy": "roc-auc pr-auc recall", "threshold": "thresholds", "gnn": "gat graph",
    "conformal": "conformal prediction set coverage", "aml": "money laundering", "laundering": "money laundering mule",
    "debar": "debarment penal measures", "natural": "natural justice show cause", "declare": "declaring classifying fraud",
}


def tokens(text: str) -> list[str]:
    out = []
    for t in re.findall(r"[a-z0-9₹][a-z0-9.\-]*", text.lower()):
        t = t.strip(".-")
        if not t or t in STOP:
            continue
        if len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
        out.append(t)
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.4, b: float = 0.7):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = np.array([len(d) for d in docs], dtype=float)
        self.avg = float(self.len.mean()) if len(docs) else 1.0
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, q: list[str]) -> np.ndarray:
        s = np.zeros(len(self.tf))
        for i, tf in enumerate(self.tf):
            for t in q:
                f = tf.get(t)
                if f:
                    s[i] += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return s


class Models:
    """Lazily loaded local models (no external API calls)."""
    _lock = threading.Lock()
    embed = None
    rerank = None
    error: str | None = None

    @classmethod
    def load(cls):
        with cls._lock:
            if cls.embed is None and cls.error is None:
                try:
                    from sentence_transformers import CrossEncoder, SentenceTransformer
                    cls.embed = SentenceTransformer(EMBED_MODEL)
                    cls.rerank = CrossEncoder(RERANK_MODEL)
                except Exception as exc:  # models unavailable: BM25-only mode, reported in the trace
                    cls.error = f"{type(exc).__name__}: {exc}"
        return cls


class HybridIndex:
    def __init__(self, docs: list[Doc]):
        self.docs = docs
        self.toks = [tokens(d.body) for d in docs]
        self.bm25 = BM25(self.toks)
        self.m = Models.load()
        self.emb = (self.m.embed.encode([d.body for d in docs], normalize_embeddings=True, batch_size=64)
                    if self.m.embed is not None else None)

    @property
    def dense_available(self) -> bool:
        return self.emb is not None

    def embed(self, texts: list[str]) -> np.ndarray | None:
        return None if self.m.embed is None else self.m.embed.encode(texts, normalize_embeddings=True)

    def dense(self, qvec: np.ndarray, allowed: np.ndarray, k: int = 15) -> list[tuple[int, float]]:
        s = self.emb @ qvec
        s = np.where(allowed, s, -np.inf)
        idx = np.argsort(-s)[:k]
        return [(int(i), float(s[i])) for i in idx if np.isfinite(s[i])]

    def keyword(self, q: list[str], allowed: np.ndarray, k: int = 15) -> list[tuple[int, float]]:
        s = np.where(allowed, self.bm25.scores(q), -np.inf)
        idx = np.argsort(-s)[:k]
        return [(int(i), float(s[i])) for i in idx if np.isfinite(s[i]) and s[i] > 0]

    @staticmethod
    def rrf(*rankings: list[tuple[int, float]], k: int = 60, top: int = 10) -> list[tuple[int, float]]:
        agg: dict[int, float] = {}
        for r in rankings:
            for rank, (i, _) in enumerate(r):
                agg[i] = agg.get(i, 0.0) + 1.0 / (k + rank + 1)
        return sorted(agg.items(), key=lambda x: -x[1])[:top]

    def cross(self, query: str, texts: list[str]) -> np.ndarray:
        if self.m.rerank is None or not texts:
            return np.zeros(len(texts))
        return np.asarray(self.m.rerank.predict([(query, t) for t in texts], batch_size=32), dtype=float)

    def prf_terms(self, q: list[str], allowed: np.ndarray, n_docs: int = 2, n_terms: int = 4) -> list[str]:
        """Pseudo-relevance feedback: the most distinctive terms of the top keyword hits."""
        hits = self.keyword(q, allowed, k=n_docs)
        c: Counter = Counter()
        for i, _ in hits:
            for t in set(self.toks[i]):
                if t not in q and len(t) > 3 and not t.isdigit():
                    c[t] += self.bm25.idf.get(t, 0)
        return [t for t, _ in c.most_common(n_terms)]
