"""
Causal transaction features.

Every feature for a transaction at minute t uses only transactions with
timestamp strictly earlier than t (same-minute transactions are excluded, so
there is no tie leakage). Computation is fully vectorised with a sorted
(group, time) key and np.searchsorted, so 5M rows take seconds.

Feature groups
--------------
TX_FEATURES        - properties of the payment itself (amount, format, currency, hour, ...)
PAYER_FEATURES     - the paying account's own history (classic per-transaction model input)
RELATIONAL_FEATURES- counterparty / network context (fan-in, pass-through, new pair, ...)

BASELINE_FEATURES = TX + PAYER           ("model without graph" in the deck)
GRAPH_FEATURES    = TX + PAYER + RELATIONAL
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import CURRENCIES, PAYMENT_FORMATS

H = 60
D = 24 * 60
_BIG = np.int64(1) << np.int64(24)  # > number of minutes in the dataset (~14,400) plus any window


def _sorted_key(groups: np.ndarray, t: np.ndarray):
    order = np.lexsort((t, groups))
    key = groups[order].astype(np.int64) * _BIG + t[order].astype(np.int64)
    return order, key


def _prior_window(groups, t, window, weights=None):
    """Count (and optional weighted sum) of strictly-earlier events of the same group within `window` minutes."""
    order, key = _sorted_key(groups, t)
    group_start = groups[order].astype(np.int64) * _BIG
    left = np.searchsorted(key, np.maximum(key - window, group_start), side="left")
    first_same_minute = np.searchsorted(key, key, side="left")
    cnt = np.maximum(first_same_minute - left, 0)
    out_cnt = np.empty_like(cnt)
    out_cnt[order] = cnt
    if weights is None:
        return out_cnt, None
    w = weights[order]
    cs = np.concatenate([[0.0], np.cumsum(w)])
    s = cs[first_same_minute] - cs[left]
    s = np.where(cnt > 0, s, 0.0)
    out_sum = np.empty_like(s)
    out_sum[order] = s
    return out_cnt, out_sum


def _prior_all(groups, t, weights=None):
    return _prior_window(groups, t, window=np.int64(_BIG - 1), weights=weights)


def _minutes_since_prior(groups, t, cap=10 * D):
    order, key = _sorted_key(groups, t)
    first_same_minute = np.searchsorted(key, key, side="left")
    prev = first_same_minute - 1
    g_sorted = groups[order]
    t_sorted = t[order]
    valid = (prev >= 0) & (g_sorted[np.clip(prev, 0, None)] == g_sorted)
    gap = np.where(valid, t_sorted - t_sorted[np.clip(prev, 0, None)], cap)
    out = np.empty_like(gap)
    out[order] = np.minimum(gap, cap)
    return out


def _distinct_prior_window(groups, partners, t, window):
    """
    Number of distinct partners a group interacted with in the prior window.
    Approximation that stays vectorised: counts first-contacts (pair's first
    event) inside the window. Exact when pairs do not repeat inside the window,
    and a lower bound otherwise - documented as an approximation.
    """
    pair = groups.astype(np.int64) * np.int64(10_000_000) + partners.astype(np.int64)
    pair_codes = pd.factorize(pair)[0]
    first_t = pd.Series(t).groupby(pair_codes).transform("min").to_numpy()
    is_first = (t == first_t).astype(np.float64)
    _, s = _prior_window(groups, t, window, weights=is_first)
    return s


TX_FEATURES = [
    "log_amount", "amount_round", "currency_mismatch", "cross_bank", "self_transfer",
    "hour", "weekday", "fmt_code", "currency_code",
]
PAYER_FEATURES = [
    "src_out_cnt_1h", "src_out_cnt_24h", "src_out_amt_24h", "src_out_cnt_all",
    "src_amt_ratio", "src_mins_since_out", "src_fmt_share",
]
RELATIONAL_FEATURES = [
    "dst_in_cnt_1h", "dst_in_cnt_24h", "dst_in_amt_24h", "dst_in_cnt_all",
    "dst_out_cnt_24h", "src_in_cnt_24h", "src_in_amt_24h", "passthrough_ratio",
    "new_pair", "pair_prior_cnt", "dst_new_senders_24h", "src_new_payees_24h",
    "dst_mins_since_in", "dst_amt_ratio",
]
BASELINE_FEATURES = TX_FEATURES + PAYER_FEATURES
GRAPH_FEATURES = TX_FEATURES + PAYER_FEATURES + RELATIONAL_FEATURES
CATEGORICAL = ["fmt_code", "currency_code"]

FEATURE_DESCRIPTIONS = {
    "log_amount": "Transaction amount (log INR)",
    "amount_round": "Amount is a round figure",
    "currency_mismatch": "Paid and received currencies differ",
    "cross_bank": "Payer and payee banks differ",
    "self_transfer": "Payer and payee are the same account",
    "hour": "Hour of day",
    "weekday": "Day of week",
    "fmt_code": "Payment format",
    "currency_code": "Payment currency",
    "src_out_cnt_1h": "Payer's payments in the previous hour",
    "src_out_cnt_24h": "Payer's payments in the previous 24 h",
    "src_out_amt_24h": "Payer's outflow in the previous 24 h (log INR)",
    "src_out_cnt_all": "Payer's total prior payments",
    "src_amt_ratio": "Amount vs payer's average prior payment",
    "src_mins_since_out": "Minutes since payer's previous payment",
    "src_fmt_share": "Share of payer's prior payments using this format",
    "dst_in_cnt_1h": "Payments received by payee in the previous hour",
    "dst_in_cnt_24h": "Payments received by payee in the previous 24 h",
    "dst_in_amt_24h": "Payee's inflow in the previous 24 h (log INR)",
    "dst_in_cnt_all": "Payee's total prior receipts",
    "dst_out_cnt_24h": "Payee's onward payments in the previous 24 h",
    "src_in_cnt_24h": "Payer's receipts in the previous 24 h",
    "src_in_amt_24h": "Payer's inflow in the previous 24 h (log INR)",
    "passthrough_ratio": "Payer's 24 h outflow / inflow (funds passed straight through)",
    "new_pair": "First ever payment from this payer to this payee",
    "pair_prior_cnt": "Prior payments on this payer-payee pair",
    "dst_new_senders_24h": "New distinct senders to payee in 24 h (fan-in)",
    "src_new_payees_24h": "New distinct payees of payer in 24 h (fan-out)",
    "dst_mins_since_in": "Minutes since payee last received funds",
    "dst_amt_ratio": "Amount vs payee's average prior receipt",
}


def compute_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return a float32 feature frame aligned with df (same index order)."""
    t = df["ts_min"].to_numpy(np.int64)
    acc_codes, _ = pd.factorize(pd.concat([df["src"], df["dst"]], ignore_index=True))
    n = len(df)
    s = acc_codes[:n].astype(np.int64)
    d = acc_codes[n:].astype(np.int64)
    amt = df["amount_inr"].to_numpy(np.float64)
    lamt = np.log1p(amt)
    fmt_code = pd.Categorical(df["fmt"], categories=PAYMENT_FORMATS).codes.astype(np.int64)
    cur_code = pd.Categorical(df["currency"], categories=CURRENCIES).codes.astype(np.int64)

    f: dict[str, np.ndarray] = {}
    f["log_amount"] = lamt
    paid = df["amount_paid"].to_numpy()
    f["amount_round"] = ((np.abs(paid - np.round(paid, -2)) < 1e-6) & (paid >= 100)).astype(float)
    f["currency_mismatch"] = (df["currency"].to_numpy() != df["currency_recv"].to_numpy()).astype(float)
    f["cross_bank"] = (df["src_bank"].to_numpy() != df["dst_bank"].to_numpy()).astype(float)
    f["self_transfer"] = (s == d).astype(float)
    f["hour"] = df["ts"].dt.hour.to_numpy().astype(float)
    f["weekday"] = df["ts"].dt.weekday.to_numpy().astype(float)
    f["fmt_code"] = fmt_code.astype(float)
    f["currency_code"] = cur_code.astype(float)

    # --- payer history ---
    c1h, _ = _prior_window(s, t, H)
    c24, a24 = _prior_window(s, t, D, weights=amt)
    call, aall = _prior_all(s, t, weights=amt)
    f["src_out_cnt_1h"] = c1h
    f["src_out_cnt_24h"] = c24
    f["src_out_amt_24h"] = np.log1p(a24)
    f["src_out_cnt_all"] = call
    f["src_amt_ratio"] = np.where(call > 0, amt / np.maximum(aall / np.maximum(call, 1), 1e-6), 1.0)
    f["src_mins_since_out"] = _minutes_since_prior(s, t)
    sf = s * 16 + fmt_code
    cfmt, _ = _prior_all(sf, t)
    f["src_fmt_share"] = np.where(call > 0, cfmt / np.maximum(call, 1), -1.0)

    # --- relational context ---
    d1h, _ = _prior_window(d, t, H)
    d24, da24 = _prior_window(d, t, D, weights=amt)
    dall, daall = _prior_all(d, t, weights=amt)
    f["dst_in_cnt_1h"] = d1h
    f["dst_in_cnt_24h"] = d24
    f["dst_in_amt_24h"] = np.log1p(da24)
    f["dst_in_cnt_all"] = dall
    f["dst_amt_ratio"] = np.where(dall > 0, amt / np.maximum(daall / np.maximum(dall, 1), 1e-6), 1.0)

    # payee's onward payments: events where the payee is the *payer*. Query the
    # src-indexed history at (d, t): build combined arrays and evaluate the query rows.
    f["dst_out_cnt_24h"] = _cross_count(groups_hist=s, t_hist=t, groups_q=d, t_q=t, window=D)[0]
    sin_cnt, sin_amt = _cross_count(groups_hist=d, t_hist=t, groups_q=s, t_q=t, window=D, weights=amt)
    f["src_in_cnt_24h"] = sin_cnt
    f["src_in_amt_24h"] = np.log1p(sin_amt)
    f["passthrough_ratio"] = np.where(sin_amt > 0, a24 / np.maximum(sin_amt, 1e-6), 0.0).clip(0, 50)

    pair = s * np.int64(1_000_000) + d
    pcodes = pd.factorize(pair)[0].astype(np.int64)
    pc, _ = _prior_all(pcodes, t)
    f["pair_prior_cnt"] = pc
    f["new_pair"] = (pc == 0).astype(float)
    f["dst_new_senders_24h"] = _distinct_prior_window(d, s, t, D)
    f["src_new_payees_24h"] = _distinct_prior_window(s, d, t, D)
    f["dst_mins_since_in"] = _minutes_since_prior(d, t)

    out = pd.DataFrame({k: np.asarray(v, dtype=np.float32) for k, v in f.items()}, index=df.index)
    return out[GRAPH_FEATURES]


def _cross_count(groups_hist, t_hist, groups_q, t_q, window, weights=None):
    """
    For each query (g, t) count history events of group g with time in [t-window, t).
    History and queries are merged into one sorted key space.
    """
    order_h = np.lexsort((t_hist, groups_hist))
    key_h = groups_hist[order_h].astype(np.int64) * _BIG + t_hist[order_h].astype(np.int64)
    key_q = groups_q.astype(np.int64) * _BIG + t_q.astype(np.int64)
    left = np.searchsorted(key_h, key_q - window, side="left")
    right = np.searchsorted(key_h, key_q, side="left")
    cnt = np.maximum(right - left, 0)
    if weights is None:
        return cnt, None
    cs = np.concatenate([[0.0], np.cumsum(weights[order_h])])
    return cnt, np.where(cnt > 0, cs[right] - cs[left], 0.0)
