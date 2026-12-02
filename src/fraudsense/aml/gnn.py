"""
Temporal-snapshot Graph Attention Network for transaction (edge) classification.

Graph
-----
* Nodes: accounts (all accounts seen in Sept 1-10).
* Snapshot at time T: every transaction with timestamp < T. Parallel payments
  on the same (payer, payee) pair are aggregated into one directed edge; a
  reverse edge with a direction flag is added so information flows both ways.
* Node features (from the snapshot only): activity counts, distinct
  counterparties, mean amounts, payment-format mix, last-24h activity.
* Edge features: log #payments on the pair, mean log amount, ACH share,
  recency, direction flag.

Model ("GAT encoder + risk head" from the design)
------------------------------------------------
    h = GAT(2 layers, 4 heads x 16 = 64-dim, edge-aware attention)
    logit(tx) = MLP([h_payer, h_payee, h_payer * h_payee, causal tx features])

Causality: a transaction in [T, T+refresh) is scored with embeddings from the
snapshot at T, i.e. only strictly earlier payments. Training uses 6-hour
refresh windows, inference uses 1-hour windows (the serving refresh cadence).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from torch import nn
from torch_geometric.nn import GATConv

from .data import PAYMENT_FORMATS, CURRENCIES
from .features import GRAPH_FEATURES

N_FMT = len(PAYMENT_FORMATS)
ACH = PAYMENT_FORMATS.index("ACH")
NODE_DIM = 10 + 2 * N_FMT
EDGE_DIM = 5


@dataclass
class EdgeStream:
    """Time-sorted transaction stream used to build snapshots."""
    src: np.ndarray
    dst: np.ndarray
    ts: np.ndarray
    lamt: np.ndarray
    fmt: np.ndarray
    pair: np.ndarray
    pair_src: np.ndarray
    pair_dst: np.ndarray
    n_nodes: int
    n_pairs: int

    @classmethod
    def from_frame(cls, df: pd.DataFrame, account_index: dict[str, int]) -> "EdgeStream":
        order = np.argsort(df["ts_min"].to_numpy(), kind="stable")
        if not np.all(order == np.arange(len(order))):
            raise ValueError("transactions must already be sorted by time")
        src = df["src"].map(account_index).to_numpy(np.int64)
        dst = df["dst"].map(account_index).to_numpy(np.int64)
        n = len(account_index)
        pair_key = src * np.int64(n) + dst
        pair, uniq = pd.factorize(pair_key)
        uniq = np.asarray(uniq, dtype=np.int64)
        fmt = pd.Categorical(df["fmt"], categories=PAYMENT_FORMATS).codes.astype(np.int64)
        return cls(
            src=src, dst=dst, ts=df["ts_min"].to_numpy(np.int64),
            lamt=np.log1p(df["amount_inr"].to_numpy(np.float64)), fmt=fmt,
            pair=pair.astype(np.int64), pair_src=uniq // n, pair_dst=uniq % n,
            n_nodes=n, n_pairs=len(uniq),
        )

    def snapshot(self, T: int) -> dict[str, torch.Tensor]:
        """Graph tensors from all payments with ts < T."""
        k = int(np.searchsorted(self.ts, T, side="left"))
        k24 = int(np.searchsorted(self.ts, T - 1440, side="left"))
        N = self.n_nodes
        s, d, la, fm, pr = self.src[:k], self.dst[:k], self.lamt[:k], self.fmt[:k], self.pair[:k]

        out_cnt = np.bincount(s, minlength=N).astype(np.float64)
        in_cnt = np.bincount(d, minlength=N).astype(np.float64)
        out_la = np.bincount(s, weights=la, minlength=N)
        in_la = np.bincount(d, weights=la, minlength=N)
        out_fmt = np.bincount(s * N_FMT + fm, minlength=N * N_FMT).reshape(N, N_FMT)
        in_fmt = np.bincount(d * N_FMT + fm, minlength=N * N_FMT).reshape(N, N_FMT)
        self_cnt = np.bincount(s[s == d], minlength=N).astype(np.float64)
        out24 = np.bincount(self.src[k24:k], minlength=N).astype(np.float64)
        in24 = np.bincount(self.dst[k24:k], minlength=N).astype(np.float64)

        pcnt = np.bincount(pr, minlength=self.n_pairs).astype(np.float64)
        active = (pcnt > 0) & (self.pair_src != self.pair_dst)
        ps, pd_ = self.pair_src[active], self.pair_dst[active]
        uniq_out = np.bincount(ps, minlength=N).astype(np.float64)
        uniq_in = np.bincount(pd_, minlength=N).astype(np.float64)

        safe_o = np.maximum(out_cnt, 1)
        safe_i = np.maximum(in_cnt, 1)
        x = np.column_stack([
            np.log1p(out_cnt), np.log1p(in_cnt), np.log1p(uniq_out), np.log1p(uniq_in),
            out_la / safe_o / 10.0, in_la / safe_i / 10.0, np.log1p(self_cnt),
            np.log1p(out24), np.log1p(in24),
            np.log1p(uniq_in) - np.log1p(uniq_out),
            out_fmt / safe_o[:, None], in_fmt / safe_i[:, None],
        ]).astype(np.float32)

        p_la = np.bincount(pr, weights=la, minlength=self.n_pairs)[active]
        p_ach = np.bincount(pr, weights=(fm == ACH).astype(float), minlength=self.n_pairs)[active]
        last = np.zeros(self.n_pairs, dtype=np.int64)
        last[pr] = self.ts[:k]  # sequential assignment: the latest payment wins
        pc = pcnt[active]
        rec = (T - last[active]) / 1440.0
        ea = np.column_stack([np.log1p(pc), p_la / pc / 10.0, p_ach / pc, np.log1p(rec)]).astype(np.float32)
        E = len(ps)
        edge_index = np.concatenate([np.stack([ps, pd_]), np.stack([pd_, ps])], axis=1)
        edge_attr = np.concatenate([
            np.column_stack([ea, np.ones(E, np.float32)]),
            np.column_stack([ea, -np.ones(E, np.float32)]),
        ])
        return {
            "x": torch.from_numpy(x),
            "edge_index": torch.from_numpy(edge_index),
            "edge_attr": torch.from_numpy(edge_attr),
            "n_edges_raw": k,
        }


class GATEncoder(nn.Module):
    def __init__(self, in_dim: int = NODE_DIM, hidden: int = 16, heads: int = 4, edge_dim: int = EDGE_DIM, dropout: float = 0.1):
        super().__init__()
        self.inp = nn.Linear(in_dim, hidden * heads)
        self.gat1 = GATConv(hidden * heads, hidden, heads=heads, edge_dim=edge_dim, dropout=dropout)
        self.gat2 = GATConv(hidden * heads, hidden, heads=heads, edge_dim=edge_dim, dropout=dropout)
        self.norm1 = nn.LayerNorm(hidden * heads)
        self.norm2 = nn.LayerNorm(hidden * heads)
        self.out_dim = hidden * heads

    def forward(self, x, edge_index, edge_attr, return_attention: bool = False):
        h0 = F.elu(self.inp(x))
        h1 = self.gat1(h0, edge_index, edge_attr)
        h1 = self.norm1(F.elu(h1) + h0)
        if return_attention:
            h2, (ei, alpha) = self.gat2(h1, edge_index, edge_attr, return_attention_weights=True)
            return self.norm2(F.elu(h2) + h1), (ei, alpha)
        h2 = self.gat2(h1, edge_index, edge_attr)
        return self.norm2(F.elu(h2) + h1)


class TxFeatureEncoder:
    """Turns the causal feature frame into a standardised dense matrix for the MLP head."""

    def __init__(self):
        self.mean: np.ndarray | None = None
        self.std: np.ndarray | None = None
        self.numeric = [c for c in GRAPH_FEATURES if c not in ("fmt_code", "currency_code")]

    def _raw(self, X: pd.DataFrame) -> np.ndarray:
        num = X[self.numeric].to_numpy(np.float64)
        num = np.sign(num) * np.log1p(np.abs(num))
        fmt = np.eye(N_FMT, dtype=np.float32)[X["fmt_code"].to_numpy().astype(int).clip(0, N_FMT - 1)]
        cur = np.eye(len(CURRENCIES), dtype=np.float32)[X["currency_code"].to_numpy().astype(int).clip(0, len(CURRENCIES) - 1)]
        return num, fmt, cur

    def fit(self, X: pd.DataFrame) -> "TxFeatureEncoder":
        num, _, _ = self._raw(X)
        self.mean = num.mean(0)
        self.std = num.std(0) + 1e-6
        return self

    def transform(self, X: pd.DataFrame) -> np.ndarray:
        num, fmt, cur = self._raw(X)
        num = ((num - self.mean) / self.std).clip(-8, 8).astype(np.float32)
        return np.concatenate([num, fmt, cur], axis=1)

    @property
    def dim(self) -> int:
        return len(self.numeric) + N_FMT + len(CURRENCIES)

    def state(self) -> dict:
        return {"mean": self.mean.tolist(), "std": self.std.tolist(), "numeric": self.numeric}

    @classmethod
    def from_state(cls, st: dict) -> "TxFeatureEncoder":
        e = cls()
        e.mean = np.asarray(st["mean"])
        e.std = np.asarray(st["std"])
        e.numeric = st["numeric"]
        return e


class GATEdgeClassifier(nn.Module):
    def __init__(self, tx_dim: int, hidden: int = 16, heads: int = 4):
        super().__init__()
        self.encoder = GATEncoder(hidden=hidden, heads=heads)
        e = self.encoder.out_dim
        self.head = nn.Sequential(
            nn.Linear(3 * e + tx_dim, 128), nn.ELU(), nn.Dropout(0.1),
            nn.Linear(128, 64), nn.ELU(), nn.Linear(64, 1),
        )

    def score(self, h: torch.Tensor, src: torch.Tensor, dst: torch.Tensor, tx: torch.Tensor) -> torch.Tensor:
        hs, hd = h[src], h[dst]
        return self.head(torch.cat([hs, hd, hs * hd, tx], dim=1)).squeeze(-1)


def train_gat(
    stream: EdgeStream,
    tx_matrix: np.ndarray,
    labels: np.ndarray,
    train_mask: np.ndarray,
    val_mask: np.ndarray,
    steps: int = 260,
    window: int = 360,
    neg_per_step: int = 6000,
    lr: float = 1e-3,
    seed: int = 42,
    log=print,
) -> tuple[GATEdgeClassifier, dict]:
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = GATEdgeClassifier(tx_dim=tx_matrix.shape[1])
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps, eta_min=lr * 0.1)

    ts = stream.ts
    tr_idx = np.where(train_mask)[0]
    t_lo, t_hi = int(ts[tr_idx].min()) + 360, int(ts[tr_idx].max())
    grid = np.arange(t_lo, t_hi - window + 1, 60)
    history = []
    best = {"auc": -1, "state": None, "step": 0}
    val_T = int(ts[np.where(val_mask)[0]].min())
    val_snap = stream.snapshot(val_T)
    v_idx = np.where(val_mask)[0]
    v_sel = np.concatenate([v_idx[labels[v_idx] == 1], rng.choice(v_idx[labels[v_idx] == 0], 60000, replace=False)])

    t0 = time.time()
    skipped = 0
    for step in range(1, steps + 1):
        model.train()
        T = int(rng.choice(grid))
        lo, hi = np.searchsorted(ts, [T, T + window], side="left")
        idx = np.arange(lo, hi)
        idx = idx[train_mask[idx]]
        pos = idx[labels[idx] == 1]
        neg = idx[labels[idx] == 0]
        if len(pos) == 0:
            continue
        neg = rng.choice(neg, min(len(neg), neg_per_step), replace=False)
        batch = np.concatenate([pos, neg])
        snap = stream.snapshot(T)
        h = model.encoder(snap["x"], snap["edge_index"], snap["edge_attr"])
        logits = model.score(h, torch.from_numpy(stream.src[batch]), torch.from_numpy(stream.dst[batch]),
                             torch.from_numpy(tx_matrix[batch]))
        y = torch.from_numpy(labels[batch].astype(np.float32))
        pw = torch.tensor(min(len(neg) / max(len(pos), 1), 40.0))
        loss = F.binary_cross_entropy_with_logits(logits, y, pos_weight=pw)
        if not torch.isfinite(loss):
            log(f"  step {step}: non-finite loss, skipped")
            if best["state"] is not None:
                model.load_state_dict(best["state"])
            sched.step()
            continue
        opt.zero_grad()
        loss.backward()
        gnorm = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        if not torch.isfinite(gnorm):
            # A rare non-finite gradient (attention over very high-degree hubs) must not
            # reach Adam's moment estimates; skip the update.
            skipped += 1
            opt.zero_grad()
            sched.step()
            continue
        opt.step()
        sched.step()
        if any(not torch.isfinite(p_).all() for p_ in model.parameters()):
            log(f"  step {step}: non-finite weights, restored best checkpoint")
            if best["state"] is not None:
                model.load_state_dict(best["state"])
        if step % 20 == 0 or step == steps:
            auc = _quick_auc(model, val_snap, stream, tx_matrix, labels, v_sel)
            history.append({"step": step, "loss": float(loss.detach()), "val_auc": auc, "sec": round(time.time() - t0), "skipped": skipped})
            log(f"  step {step:4d} loss {float(loss.detach()):.4f} val-AUC(stale snapshot) {auc:.4f} skipped {skipped} [{time.time() - t0:.0f}s]")
            if auc > best["auc"]:
                best = {"auc": auc, "state": {k: v.clone() for k, v in model.state_dict().items()}, "step": step}
    model.load_state_dict(best["state"])
    return model, {"history": history, "best_step": best["step"], "best_val_auc": best["auc"], "skipped_steps": skipped}


@torch.no_grad()
def _quick_auc(model, snap, stream, tx_matrix, labels, sel) -> float:
    from sklearn.metrics import roc_auc_score
    model.eval()
    h = model.encoder(snap["x"], snap["edge_index"], snap["edge_attr"])
    p = model.score(h, torch.from_numpy(stream.src[sel]), torch.from_numpy(stream.dst[sel]),
                    torch.from_numpy(tx_matrix[sel])).numpy()
    if not np.isfinite(p).all():
        return -1.0
    return float(roc_auc_score(labels[sel], p))


@torch.no_grad()
def infer_gat(model: GATEdgeClassifier, stream: EdgeStream, tx_matrix: np.ndarray, rows: np.ndarray,
              refresh: int = 60, log=print, keep_embeddings_at: int | None = None):
    """
    Score `rows` (indices into the stream) with hourly-refreshed snapshots.
    Returns logits for every row, and optionally the node embeddings of the
    last snapshot at or before `keep_embeddings_at` (used for serving).
    """
    model.eval()
    logits = np.zeros(len(rows), dtype=np.float32)
    ts = stream.ts[rows]
    starts = (ts // refresh) * refresh
    kept = None
    t0 = time.time()
    uniq = np.unique(starts)
    for i, T in enumerate(uniq):
        m = starts == T
        r = rows[m]
        snap = stream.snapshot(int(T))
        h = model.encoder(snap["x"], snap["edge_index"], snap["edge_attr"])
        logits[m] = model.score(h, torch.from_numpy(stream.src[r]), torch.from_numpy(stream.dst[r]),
                                torch.from_numpy(tx_matrix[r])).numpy()
        if keep_embeddings_at is not None and T <= keep_embeddings_at:
            kept = (int(T), h.numpy().astype(np.float16))
        if (i + 1) % 24 == 0:
            log(f"  inferred {i + 1}/{len(uniq)} snapshots [{time.time() - t0:.0f}s]")
    return logits, kept


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))


def logit(p):
    p = np.clip(p, 1e-7, 1 - 1e-7)
    return np.log(p / (1 - p))


def count_parameters(model: nn.Module) -> int:
    return int(sum(p.numel() for p in model.parameters()))


__all__ = [
    "EdgeStream", "GATEncoder", "GATEdgeClassifier", "TxFeatureEncoder", "train_gat", "infer_gat",
    "sigmoid", "logit", "count_parameters", "NODE_DIM", "EDGE_DIM", "math",
]
