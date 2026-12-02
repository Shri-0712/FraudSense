"""
In-memory feature store for scoring new payments at serving time.

Holds the database's payment history indexed by account and computes the
same causal features as fraudsense.aml.features.compute_features for one new
payment (only payments strictly before the new payment's minute are used).
New payments are appended so subsequent scores see them, i.e. the graph and
the features update dynamically as payments arrive.
"""
from __future__ import annotations

from bisect import bisect_left, insort
from collections import defaultdict

import numpy as np
import pandas as pd

from .data import CURRENCIES, PAYMENT_FORMATS
from .features import GRAPH_FEATURES

H, D = 60, 1440


class LiveFeatureStore:
    def __init__(self, df: pd.DataFrame | None = None):
        # account -> sorted list of (ts, amount, counterparty, fmt_code)
        self.out: dict[str, list[tuple]] = defaultdict(list)
        self.inn: dict[str, list[tuple]] = defaultdict(list)
        self.pair_first: dict[tuple[str, str], int] = {}
        if df is not None and len(df):
            fmt = pd.Categorical(df["fmt"], categories=PAYMENT_FORMATS).codes
            for s, d, t, a, f in zip(df["src"].to_numpy(), df["dst"].to_numpy(), df["ts_min"].to_numpy(),
                                     df["amount_inr"].to_numpy(), fmt):
                self.out[s].append((int(t), float(a), d, int(f)))
                self.inn[d].append((int(t), float(a), s, int(f)))
                k = (s, d)
                if k not in self.pair_first or t < self.pair_first[k]:
                    self.pair_first[k] = int(t)
            for lst in (self.out, self.inn):
                for v in lst.values():
                    v.sort(key=lambda r: r[0])

    def add(self, src: str, dst: str, ts_min: int, amount_inr: float, fmt: str) -> None:
        f = PAYMENT_FORMATS.index(fmt) if fmt in PAYMENT_FORMATS else -1
        insort(self.out[src], (int(ts_min), float(amount_inr), dst, f))
        insort(self.inn[dst], (int(ts_min), float(amount_inr), src, f))
        k = (src, dst)
        self.pair_first[k] = min(self.pair_first.get(k, ts_min), int(ts_min))

    def history_count(self, acc: str) -> int:
        return len(self.out.get(acc, ())) + len(self.inn.get(acc, ()))

    @staticmethod
    def _prior(lst: list[tuple], t: int, window: int | None = None) -> list[tuple]:
        times = [r[0] for r in lst]
        hi = bisect_left(times, t)
        lo = 0 if window is None else bisect_left(times, t - window)
        return lst[lo:hi]

    def features(self, src: str, dst: str, ts: pd.Timestamp, ts_min: int, amount_inr: float, amount_paid: float,
                 fmt: str, currency: str, currency_recv: str, src_bank: str, dst_bank: str) -> pd.DataFrame:
        t = int(ts_min)
        out_s, in_d = self.out.get(src, []), self.inn.get(dst, [])
        in_s, out_d = self.inn.get(src, []), self.out.get(dst, [])
        fcode = PAYMENT_FORMATS.index(fmt) if fmt in PAYMENT_FORMATS else 0

        s1h, s24, sall = self._prior(out_s, t, H), self._prior(out_s, t, D), self._prior(out_s, t)
        d1h, d24, dall = self._prior(in_d, t, H), self._prior(in_d, t, D), self._prior(in_d, t)
        sin24 = self._prior(in_s, t, D)
        dout24 = self._prior(out_d, t, D)
        a24 = sum(r[1] for r in s24)
        aall = sum(r[1] for r in sall)
        da24 = sum(r[1] for r in d24)
        daall = sum(r[1] for r in dall)
        sin_amt = sum(r[1] for r in sin24)
        pair_prior = sum(1 for r in sall if r[2] == dst)

        def gap(lst):
            return min(t - lst[-1][0], 10 * D) if lst else 10 * D

        new_senders = sum(1 for r in d24 if self.pair_first.get((r[2], dst)) == r[0])
        new_payees = sum(1 for r in s24 if self.pair_first.get((src, r[2])) == r[0])
        paid = float(amount_paid)
        f = {
            "log_amount": np.log1p(amount_inr),
            "amount_round": float(abs(paid - round(paid, -2)) < 1e-6 and paid >= 100),
            "currency_mismatch": float(currency != currency_recv),
            "cross_bank": float(src_bank != dst_bank),
            "self_transfer": float(src == dst),
            "hour": float(ts.hour), "weekday": float(ts.weekday()),
            "fmt_code": float(fcode),
            "currency_code": float(CURRENCIES.index(currency) if currency in CURRENCIES else 0),
            "src_out_cnt_1h": len(s1h), "src_out_cnt_24h": len(s24), "src_out_amt_24h": np.log1p(a24),
            "src_out_cnt_all": len(sall),
            "src_amt_ratio": amount_inr / max(aall / len(sall), 1e-6) if sall else 1.0,
            "src_mins_since_out": gap(sall),
            "src_fmt_share": (sum(1 for r in sall if r[3] == fcode) / len(sall)) if sall else -1.0,
            "dst_in_cnt_1h": len(d1h), "dst_in_cnt_24h": len(d24), "dst_in_amt_24h": np.log1p(da24),
            "dst_in_cnt_all": len(dall),
            "dst_out_cnt_24h": len(dout24),
            "src_in_cnt_24h": len(sin24), "src_in_amt_24h": np.log1p(sin_amt),
            "passthrough_ratio": float(np.clip(a24 / max(sin_amt, 1e-6), 0, 50)) if sin_amt > 0 else 0.0,
            "new_pair": float(pair_prior == 0), "pair_prior_cnt": pair_prior,
            "dst_new_senders_24h": new_senders, "src_new_payees_24h": new_payees,
            "dst_mins_since_in": gap(dall),
            "dst_amt_ratio": amount_inr / max(daall / len(dall), 1e-6) if dall else 1.0,
        }
        return pd.DataFrame([{k: np.float32(f[k]) for k in GRAPH_FEATURES}])
