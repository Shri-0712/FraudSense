"""
Measure the structural pattern detectors against IBM AMLworld ground truth.

For each annotated laundering attempt we run the detectors on every one of its
transactions and record which pattern families fired for the attempt. We also
run them on a random sample of legitimate transactions to estimate how often
each detector fires on normal traffic (false-alarm rate).

    python scripts/validate_patterns.py      -> reports/pattern_validation.json
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402

from fraudsense.aml.data import load_transactions  # noqa: E402
from fraudsense.aml.patterns import GROUND_TRUTH_FAMILY, EdgeIndex, detect_all  # noqa: E402


def main(n_legit: int = 3000, seed: int = 7):
    t0 = time.time()
    df = load_transactions()
    ix = EdgeIndex(df)
    print(f"Edge index ready: {len(ix.eid):,d} non-self payments, {len(ix.accounts):,d} accounts [{time.time() - t0:.0f}s]")

    ann = df[(df["attempt_id"] >= 0) & (df["src"] != df["dst"])]
    per_attempt: dict[int, set[str]] = defaultdict(set)
    attempt_type = ann.groupby("attempt_id")["pattern_type"].first().to_dict()
    tx_hits = Counter()
    for i, (eid, att) in enumerate(zip(ann["event_id"].to_numpy(), ann["attempt_id"].to_numpy())):
        found = {p["type"] for p in detect_all(ix, int(eid))}
        per_attempt[int(att)] |= found
        if found & GROUND_TRUTH_FAMILY[attempt_type[int(att)]]:
            tx_hits[attempt_type[int(att)]] += 1
        if (i + 1) % 500 == 0:
            print(f"  {i + 1}/{len(ann)} annotated transactions [{time.time() - t0:.0f}s]")

    by_type = {}
    for ptype, fam in GROUND_TRUTH_FAMILY.items():
        atts = [a for a, tt in attempt_type.items() if tt == ptype]
        if not atts:
            continue
        exact = {"CYCLE": "CYCLE", "FAN-OUT": "FAN_OUT", "FAN-IN": "FAN_IN", "SCATTER-GATHER": "SCATTER_GATHER",
                 "GATHER-SCATTER": "GATHER_SCATTER"}.get(ptype)
        n_tx = int((ann["pattern_type"] == ptype).sum())
        by_type[ptype] = {
            "attempts": len(atts),
            "attempt_detected_family": round(float(np.mean([bool(per_attempt[a] & fam) for a in atts])), 3),
            "attempt_detected_exact": round(float(np.mean([exact in per_attempt[a] for a in atts])), 3) if exact else None,
            "attempt_any_structure": round(float(np.mean([bool(per_attempt[a] - {"BURST", "RAPID_PASS_THROUGH"}) for a in atts])), 3),
            "transactions": n_tx,
            "transaction_level_family_hit": round(tx_hits[ptype] / max(n_tx, 1), 3),
        }
        print(ptype, by_type[ptype])

    rng = np.random.default_rng(seed)
    legit = df[(df["label"] == 0) & (df["src"] != df["dst"])]["event_id"].to_numpy()
    sample = rng.choice(legit, n_legit, replace=False)
    fires = Counter()
    any_struct = 0
    for eid in sample:
        found = {p["type"] for p in detect_all(ix, int(eid))}
        fires.update(found)
        if found - {"BURST", "RAPID_PASS_THROUGH"}:
            any_struct += 1
    legit_rate = {k: round(v / n_legit, 4) for k, v in sorted(fires.items())}
    print("False-alarm rate on legitimate payments:", legit_rate)

    out = {
        "method": "Detectors run on every annotated laundering transaction (ground truth: HI-Small_Patterns.txt) "
                  "and on a random sample of legitimate transactions. 'family' maps each ground-truth type to the "
                  "detector(s) that describe it (see GROUND_TRUTH_FAMILY).",
        "family_map": {k: sorted(v) for k, v in GROUND_TRUTH_FAMILY.items()},
        "by_ground_truth_type": by_type,
        "legit_sample_size": n_legit,
        "legit_fire_rate_by_detector": legit_rate,
        "legit_any_structural_rate": round(any_struct / n_legit, 4),
        "runtime_s": round(time.time() - t0, 1),
    }
    (ROOT / "reports" / "pattern_validation.json").write_text(json.dumps(out, indent=2))
    print(f"Saved reports/pattern_validation.json [{time.time() - t0:.0f}s]")


if __name__ == "__main__":
    main()
