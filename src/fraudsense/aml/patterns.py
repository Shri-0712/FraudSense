"""
Structural money-movement pattern detectors.

Given one transaction, these detectors search the time-bounded neighbourhood
of its payer and payee for the laundering topologies documented in the AML
literature (and annotated in the IBM AMLworld ground truth):

    CYCLE            funds return to their origin through a time-ordered ring
    FAN_OUT          one account disperses to many distinct recipients
    FAN_IN           many distinct senders converge on one account
    SCATTER_GATHER   source -> several intermediaries -> one common sink
    GATHER_SCATTER   many senders -> hub -> many recipients
    LAYERING_CHAIN   funds hop through a time-ordered chain of low-activity accounts
    BURST            an account's payment rate spikes far above its own baseline
    RAPID_PASS_THROUGH  an account forwards most of what it just received

Every detection returns the member accounts and transaction ids so the UI can
highlight exactly the evidence, plus a one-line human-readable summary.
Detector precision/recall against the ground truth is measured by
scripts/validate_patterns.py and reported in reports/pattern_validation.json.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

DAY = 1440
WINDOW = 4 * DAY          # neighbourhood window either side of the transaction
HUB_DEGREE = 300          # accounts above this many payments in the window are treated as hubs (banks, payroll, merchants)
FAN_MIN = 5
MAX_CYCLE_HOPS = 12


@dataclass
class Pattern:
    type: str
    accounts: list[str]
    edges: list[int]                  # event ids
    score: float
    summary: str
    evidence: dict = field(default_factory=dict)
    center: str | None = None

    def to_dict(self) -> dict:
        return {
            "type": self.type, "accounts": self.accounts, "edges": [int(e) for e in self.edges],
            "score": round(float(self.score), 3), "summary": self.summary,
            "evidence": self.evidence, "center": self.center,
        }


class EdgeIndex:
    """Account-indexed, time-sorted adjacency over a transaction table (self-transfers removed)."""

    def __init__(self, df: pd.DataFrame):
        df = df[df["src"] != df["dst"]]
        codes, uniques = pd.factorize(pd.concat([df["src"], df["dst"]], ignore_index=True))
        n = len(df)
        self.accounts = np.asarray(uniques, dtype=object)
        self.code = {a: i for i, a in enumerate(self.accounts)}
        self.src = codes[:n].astype(np.int64)
        self.dst = codes[n:].astype(np.int64)
        self.ts = df["ts_min"].to_numpy(np.int64)
        self.amt = df["amount_inr"].to_numpy(np.float64)
        self.eid = df["event_id"].to_numpy(np.int64)
        self.row_of = pd.Series(np.arange(n), index=self.eid)
        N = len(self.accounts)
        self._out = np.lexsort((self.ts, self.src))
        self._in = np.lexsort((self.ts, self.dst))
        self._out_ptr = np.searchsorted(self.src[self._out], np.arange(N + 1))
        self._in_ptr = np.searchsorted(self.dst[self._in], np.arange(N + 1))

    # ---- adjacency
    def out_edges(self, a: int, t0: int, t1: int) -> np.ndarray:
        seg = self._out[self._out_ptr[a]:self._out_ptr[a + 1]]
        lo, hi = np.searchsorted(self.ts[seg], [t0, t1], side="left")
        return seg[lo:hi]

    def in_edges(self, a: int, t0: int, t1: int) -> np.ndarray:
        seg = self._in[self._in_ptr[a]:self._in_ptr[a + 1]]
        lo, hi = np.searchsorted(self.ts[seg], [t0, t1], side="left")
        return seg[lo:hi]

    def degree(self, a: int, t0: int, t1: int) -> int:
        return len(self.out_edges(a, t0, t1)) + len(self.in_edges(a, t0, t1))

    def name(self, a: int) -> str:
        return str(self.accounts[a])


# ----------------------------------------------------------------------------- detectors
def _fan(ix: EdgeIndex, a: int, t0: int, t1: int, direction: str) -> Pattern | None:
    e = ix.out_edges(a, t0, t1) if direction == "out" else ix.in_edges(a, t0, t1)
    if len(e) < FAN_MIN:
        return None
    if ix.degree(a, t0, t1) > HUB_DEGREE:
        return None
    others = ix.dst[e] if direction == "out" else ix.src[e]
    uniq_all, per_cp = np.unique(others, return_counts=True)
    # Laundering fans pay (or are paid by) each counterparty once or twice;
    # recurring business relationships (payroll, suppliers) repeat. Count only
    # the one-shot counterparties so a hub's routine traffic does not hide the fan.
    uniq = uniq_all[per_cp <= 2]
    one_shot = float(len(uniq) / len(uniq_all))
    if len(uniq) < FAN_MIN or one_shot < 0.5:
        return None
    keep = np.isin(others, uniq)
    e, others = e[keep], others[keep]
    first = pd.Series(e).groupby(others).first().to_numpy()
    span_h = (ix.ts[e].max() - ix.ts[e].min()) / 60
    total = ix.amt[e].sum()
    kind = "FAN_OUT" if direction == "out" else "FAN_IN"
    verb = "sent funds to" if direction == "out" else "received funds from"
    return Pattern(
        type=kind, center=ix.name(a),
        accounts=[ix.name(a)] + [ix.name(o) for o in uniq],
        edges=list(ix.eid[first]),
        score=min(1.0, len(uniq) / 12),
        summary=f"{ix.name(a)} {verb} {len(uniq)} distinct accounts within {span_h:.0f} h (₹{total:,.0f}).",
        evidence={"distinct_counterparties": int(len(uniq)), "payments": int(len(e)), "span_hours": round(span_h, 1),
                  "one_shot_share": round(one_shot, 2),
                  "total_inr": round(float(total), 2)},
    )


def detect_cycle(ix: EdgeIndex, row: int) -> Pattern | None:
    """Time-respecting cycle through the edge (meet-in-the-middle temporal BFS)."""
    u, v, t = ix.src[row], ix.dst[row], ix.ts[row]
    lo, hi = t - WINDOW, t + WINDOW
    max_half = MAX_CYCLE_HOPS // 2 + 1

    # forward from v with non-decreasing time: earliest arrival
    fwd = {v: (t, None)}
    q = deque([(v, 0)])
    while q:
        node, depth = q.popleft()
        if depth >= max_half:
            continue
        if node != v and ix.degree(node, lo, hi) > HUB_DEGREE:
            continue
        for e in ix.out_edges(node, fwd[node][0], hi):
            nxt = ix.dst[e]
            if nxt not in fwd or ix.ts[e] < fwd[nxt][0]:
                if nxt not in fwd:
                    q.append((nxt, depth + 1))
                fwd[nxt] = (ix.ts[e], e)
    # backward from u with non-increasing time: latest departure
    bwd = {u: (t, None)}
    q = deque([(u, 0)])
    while q:
        node, depth = q.popleft()
        if depth >= max_half:
            continue
        if node != u and ix.degree(node, lo, hi) > HUB_DEGREE:
            continue
        for e in ix.in_edges(node, lo, bwd[node][0] + 1):
            prv = ix.src[e]
            if prv not in bwd or ix.ts[e] > bwd[prv][0]:
                if prv not in bwd:
                    q.append((prv, depth + 1))
                bwd[prv] = (ix.ts[e], e)
    # The meeting node closes the ring: the backward chain starts there (earliest
    # payment) and the forward chain ends there (latest payment), so no time test.
    meet = [x for x in fwd if x in bwd]
    if not meet:
        return None
    best = None
    for x in meet:
        path_f, n = [], x
        while fwd[n][1] is not None:
            e = fwd[n][1]
            path_f.append(e)
            n = ix.src[e]
        path_b, n = [], x
        while bwd[n][1] is not None:
            e = bwd[n][1]
            path_b.append(e)
            n = ix.dst[e]
        edges = list(reversed(path_f)) + path_b  # v -> ... -> x -> ... -> u
        nodes = [v] + [ix.dst[e] for e in edges]
        if len(set(nodes)) != len(nodes) or u in nodes[:-1]:
            continue
        hops = len(edges) + 1
        if hops < 2 or hops > MAX_CYCLE_HOPS:
            continue
        if best is None or hops < best[0]:
            best = (hops, edges)
    if best is None:
        return None
    hops, edges = best
    all_edges = [row] + edges
    accts = [ix.name(u)] + [ix.name(ix.dst[e]) for e in all_edges[:-1]]
    span_h = (ix.ts[all_edges].max() - ix.ts[all_edges].min()) / 60
    return Pattern(
        type="CYCLE", center=ix.name(u), accounts=accts, edges=list(ix.eid[all_edges]),
        score=min(1.0, 0.6 + 0.05 * hops),
        summary=f"Funds travel a {hops}-hop ring and return to {ix.name(u)} within {span_h:.0f} h.",
        evidence={"hops": int(hops), "span_hours": round(span_h, 1),
                  "amounts_inr": [round(float(ix.amt[e]), 2) for e in all_edges]},
    )


def detect_scatter_gather(ix: EdgeIndex, row: int) -> Pattern | None:
    u, v, t = ix.src[row], ix.dst[row], ix.ts[row]
    lo, hi = t - WINDOW, t + WINDOW
    cands = []
    # (a) u is the source, v an intermediary
    for src_, mid in [(u, v)]:
        if ix.degree(src_, lo, hi) > HUB_DEGREE:
            continue
        mids_e = ix.out_edges(src_, lo, hi)
        mids = set(ix.dst[mids_e].tolist())
        for e in ix.out_edges(mid, t, hi):
            sink = ix.dst[e]
            if sink in (src_, mid) or ix.degree(sink, lo, hi) > HUB_DEGREE:
                continue
            sink_in = ix.in_edges(sink, lo, hi)
            shared = [x for x in sink_in if ix.src[x] in mids]
            via = {ix.src[x] for x in shared}
            if len(via) >= 3:
                cands.append((src_, sink, via, mids_e, shared))
    # (b) u is an intermediary, v the sink
    if ix.degree(v, lo, hi) <= HUB_DEGREE:
        sink_in = ix.in_edges(v, lo, hi)
        feeders = set(ix.src[sink_in].tolist())
        for e in ix.in_edges(u, lo, t + 1):
            s = ix.src[e]
            if s == v or ix.degree(s, lo, hi) > HUB_DEGREE:
                continue
            s_out = ix.out_edges(s, lo, hi)
            via = set(ix.dst[s_out].tolist()) & feeders
            if len(via) >= 3:
                shared = [x for x in sink_in if ix.src[x] in via]
                cands.append((s, v, via, s_out, shared))
    if not cands:
        return None
    s, sink, via, out_e, in_e = max(cands, key=lambda c: len(c[2]))
    out_e = [e for e in out_e if ix.dst[e] in via]
    edges = list(dict.fromkeys(list(out_e) + list(in_e)))
    return Pattern(
        type="SCATTER_GATHER", center=ix.name(s),
        accounts=[ix.name(s)] + [ix.name(m) for m in via] + [ix.name(sink)],
        edges=list(ix.eid[edges]), score=min(1.0, 0.5 + 0.08 * len(via)),
        summary=f"{ix.name(s)} split funds across {len(via)} intermediaries that all paid {ix.name(sink)}.",
        evidence={"intermediaries": int(len(via)), "source": ix.name(s), "sink": ix.name(sink)},
    )


def detect_gather_scatter(ix: EdgeIndex, row: int) -> Pattern | None:
    u, v, t = ix.src[row], ix.dst[row], ix.ts[row]
    lo, hi = t - WINDOW, t + WINDOW
    best = None
    for hub in (v, u):
        if ix.degree(hub, lo, hi) > HUB_DEGREE:
            continue
        ins = ix.in_edges(hub, lo, hi)
        outs = ix.out_edges(hub, lo, hi)
        s_u, s_c = np.unique(ix.src[ins], return_counts=True)
        r_u, r_c = np.unique(ix.dst[outs], return_counts=True)
        senders, receivers = s_u[s_c <= 2], r_u[r_c <= 2]
        ins = ins[np.isin(ix.src[ins], senders)]
        outs = outs[np.isin(ix.dst[outs], receivers)]
        if len(senders) >= 3 and len(receivers) >= 3 and np.median(ix.ts[outs]) > np.median(ix.ts[ins]):
            k = min(len(senders), len(receivers))
            if best is None or k > best[0]:
                best = (k, hub, ins, outs, senders, receivers)
    if best is None:
        return None
    _, hub, ins, outs, senders, receivers = best
    return Pattern(
        type="GATHER_SCATTER", center=ix.name(hub),
        accounts=[ix.name(hub)] + [ix.name(a) for a in senders] + [ix.name(a) for a in receivers],
        edges=list(ix.eid[np.concatenate([ins, outs])]), score=min(1.0, 0.5 + 0.05 * best[0]),
        summary=f"{ix.name(hub)} collected from {len(senders)} senders, then redistributed to {len(receivers)} recipients.",
        evidence={"senders": int(len(senders)), "recipients": int(len(receivers))},
    )


def detect_layering_chain(ix: EdgeIndex, row: int, min_hops: int = 4) -> Pattern | None:
    """Longest time-ordered chain through low-activity accounts that includes the edge."""
    u, v, t = ix.src[row], ix.dst[row], ix.ts[row]
    lo, hi = t - WINDOW, t + WINDOW

    def walk(start, t_ref, forward):
        chain, node, tt, seen = [], start, t_ref, {u, v}
        for _ in range(8):
            if ix.degree(node, lo, hi) > 40:
                break
            es = ix.out_edges(node, tt, min(hi, tt + 2 * DAY)) if forward else ix.in_edges(node, max(lo, tt - 2 * DAY), tt + 1)
            es = [e for e in es if (ix.dst[e] if forward else ix.src[e]) not in seen]
            if not es:
                break
            e = es[0] if forward else es[-1]
            chain.append(e)
            node = ix.dst[e] if forward else ix.src[e]
            seen.add(node)
            tt = ix.ts[e]
        return chain

    after = walk(v, t, True)
    before = walk(u, t, False)
    edges = list(reversed(before)) + [row] + after
    if len(edges) < min_hops:
        return None
    nodes = [ix.src[edges[0]]] + [ix.dst[e] for e in edges]
    span_h = (ix.ts[edges].max() - ix.ts[edges].min()) / 60
    return Pattern(
        type="LAYERING_CHAIN", center=ix.name(u), accounts=[ix.name(n) for n in nodes],
        edges=list(ix.eid[edges]), score=min(1.0, 0.3 + 0.1 * len(edges)),
        summary=f"Funds hop through a {len(edges)}-step chain of low-activity accounts in {span_h:.0f} h.",
        evidence={"hops": int(len(edges)), "span_hours": round(span_h, 1)},
    )


def detect_burst(ix: EdgeIndex, row: int) -> Pattern | None:
    """>= 5 payments to/from >= 4 distinct counterparties inside one hour, against a quiet prior day."""
    u, v, t = ix.src[row], ix.dst[row], ix.ts[row]
    best = None
    for acc, kind in ((u, "out"), (v, "in")):
        e = ix.out_edges(acc, t - 60, t + 61) if kind == "out" else ix.in_edges(acc, t - 60, t + 61)
        if len(e) < 5:
            continue
        ts = ix.ts[e]
        win = np.searchsorted(ts, ts + 60, side="left") - np.arange(len(ts))
        peak_i = int(np.argmax(win))
        peak = int(win[peak_i])
        members = e[peak_i:peak_i + peak]
        cps = ix.dst[members] if kind == "out" else ix.src[members]
        if peak < 5 or len(np.unique(cps)) < 4:
            continue
        t_peak = int(ix.ts[members[0]])
        prior = ix.out_edges(acc, t_peak - DAY, t_peak) if kind == "out" else ix.in_edges(acc, t_peak - DAY, t_peak)
        base = len(prior) / 24.0
        if peak < 8 * max(base, 0.25):
            continue
        if best is None or peak > best[0]:
            best = (peak, acc, kind, members, base)
    if best is None:
        return None
    peak, acc, kind, members, base = best
    return Pattern(
        type="BURST", center=ix.name(acc),
        accounts=[ix.name(acc)] + sorted({ix.name(ix.dst[e] if kind == "out" else ix.src[e]) for e in members}),
        edges=list(ix.eid[members]), score=min(1.0, peak / 12),
        summary=f"{ix.name(acc)} {'made' if kind == 'out' else 'received'} {peak} payments within one hour "
                f"(previous 24 h average: {base:.1f}/hour).",
        evidence={"peak_per_hour": peak, "baseline_per_hour": round(base, 2), "direction": kind},
    )


def detect_pass_through(ix: EdgeIndex, row: int) -> Pattern | None:
    u, v, t, amt = ix.src[row], ix.dst[row], ix.ts[row], ix.amt[row]
    if ix.degree(v, t - WINDOW, t + WINDOW) > 40:
        return None
    outs = ix.out_edges(v, t, t + 12 * 60)
    outs = outs[ix.dst[outs] != u] if len(outs) else outs
    if len(outs) == 0:
        return None
    fwd = ix.amt[outs].sum()
    ratio = fwd / max(amt, 1e-9)
    if not 0.6 <= ratio <= 1.25:
        return None
    delay_h = (ix.ts[outs].min() - t) / 60
    return Pattern(
        type="RAPID_PASS_THROUGH", center=ix.name(v),
        accounts=[ix.name(u), ix.name(v)] + sorted({ix.name(ix.dst[e]) for e in outs}),
        edges=[int(ix.eid[row])] + list(ix.eid[outs]), score=min(1.0, 0.4 + 0.3 * min(ratio, 2)),
        summary=f"{ix.name(v)} forwarded {min(ratio, 9.99):.0%} of the amount onward, first transfer {delay_h:.1f} h after receipt.",
        evidence={"forwarded_ratio": round(float(ratio), 3), "first_forward_delay_hours": round(float(delay_h), 2),
                  "onward_payments": int(len(outs))},
    )


def detect_all(ix: EdgeIndex, event_id: int) -> list[dict]:
    """Run every detector for one transaction; returns a list of pattern dicts sorted by score."""
    if event_id not in ix.row_of.index:
        return []
    row = int(ix.row_of[event_id])
    u, v, t = ix.src[row], ix.dst[row], ix.ts[row]
    lo, hi = t - WINDOW, t + WINDOW
    found: list[Pattern] = []
    for det in (detect_cycle, detect_scatter_gather, detect_gather_scatter, detect_burst, detect_pass_through):
        try:
            p = det(ix, row)
        except Exception:  # a detector must never break scoring/enrichment
            p = None
        if p:
            found.append(p)
    for acc, d in ((u, "out"), (v, "in"), (v, "out"), (u, "in")):
        p = _fan(ix, acc, lo, hi, d)
        if p and p.type not in {f.type for f in found if f.center == p.center}:
            found.append(p)
    structural = {f.type for f in found} - {"BURST", "RAPID_PASS_THROUGH"}
    if not structural:
        p = detect_layering_chain(ix, row)
        if p:
            found.append(p)
    return [p.to_dict() for p in sorted(found, key=lambda p: -p.score)]


# Ground-truth families: which detector should fire for each annotated AMLworld type
GROUND_TRUTH_FAMILY = {
    "CYCLE": {"CYCLE"},
    "FAN-OUT": {"FAN_OUT"},
    "FAN-IN": {"FAN_IN"},
    "SCATTER-GATHER": {"SCATTER_GATHER"},
    "GATHER-SCATTER": {"GATHER_SCATTER", "FAN_IN", "FAN_OUT"},
    "STACK": {"LAYERING_CHAIN", "SCATTER_GATHER", "FAN_OUT", "FAN_IN"},
    "BIPARTITE": {"LAYERING_CHAIN", "FAN_OUT", "FAN_IN"},
    "RANDOM": {"LAYERING_CHAIN", "CYCLE"},
}
