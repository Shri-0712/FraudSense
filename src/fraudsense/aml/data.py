"""
Loading and normalisation of the IBM AMLworld HI-Small dataset.

Source (CDLA-Sharing-1.0): Altman et al., "Realistic Synthetic Financial
Transactions for Anti-Money Laundering Models", NeurIPS 2023 Datasets track.
Mirror used by scripts/download_data.py: huggingface.co/datasets/OsamaMIT/IBM-AML-HI-Small

The raw files stay in data/raw/ibm_aml/ (git-ignored). This module turns them
into one tidy, time-ordered frame:

    event_id, ts, ts_min, src, dst, src_bank, dst_bank, amount_paid, currency,
    currency_recv, amount_inr, fmt, label, attempt_id, pattern_type

* Accounts are identified as "<bank>-<account>" because 8 raw account numbers
  appear under more than one bank.
* Amounts are converted to INR at fixed, approximate September-2022 reference
  rates (FX_TO_INR). This is for display and thresholds only; the model sees
  log-scaled INR amounts.
* Sept 11-18 contain ~1,100 rows that are almost all laundering (a known tail
  artefact of the generator). They are excluded (END_DATE) so the model cannot
  learn "late date => fraud".
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import get_project_root

RAW_DIR = get_project_root() / "data" / "raw" / "ibm_aml"
PROCESSED_DIR = get_project_root() / "data" / "processed"
TRANS_FILE = "HI-Small_Trans.csv"
PATTERN_FILE = "HI-Small_Patterns.txt"
ACCOUNTS_FILE = "HI-Small_accounts.csv"

START_DATE = pd.Timestamp("2022-09-01")
END_DATE = pd.Timestamp("2022-09-11")  # exclusive

# Approximate September 2022 reference rates (INR per 1 unit). Documented in docs/DATASET.md.
FX_TO_INR = {
    "US Dollar": 79.8, "Euro": 79.6, "Swiss Franc": 82.5, "Yuan": 11.4, "Shekel": 23.3,
    "Rupee": 1.0, "UK Pound": 92.0, "Yen": 0.56, "Ruble": 1.32, "Bitcoin": 1_596_000.0,
    "Canadian Dollar": 60.5, "Australian Dollar": 54.0, "Mexican Peso": 3.98,
    "Saudi Riyal": 21.2, "Brazil Real": 15.3,
}
PAYMENT_FORMATS = ["ACH", "Bitcoin", "Cash", "Cheque", "Credit Card", "Reinvestment", "Wire"]
CURRENCIES = sorted(FX_TO_INR)

PATTERN_TYPES = [
    "FAN-OUT", "FAN-IN", "CYCLE", "GATHER-SCATTER", "SCATTER-GATHER", "STACK", "BIPARTITE", "RANDOM",
]

_COLS = ["ts", "from_bank", "src_acct", "to_bank", "dst_acct", "amount_recv", "currency_recv",
         "amount_paid", "currency", "fmt", "label"]


def _read_trans(path: Path) -> pd.DataFrame:
    df = pd.read_csv(
        path,
        dtype={"From Bank": str, "To Bank": str, "Account": str, "Account.1": str},
    )
    df.columns = _COLS
    df["ts"] = pd.to_datetime(df["ts"], format="%Y/%m/%d %H:%M")
    return df


def parse_patterns(path: Path | None = None) -> pd.DataFrame:
    """Parse HI-Small_Patterns.txt into one row per (attempt, transaction)."""
    path = path or RAW_DIR / PATTERN_FILE
    rows: list[list[str]] = []
    attempt = -1
    ptype = None
    detail = ""
    head = re.compile(r"BEGIN LAUNDERING ATTEMPT - ([A-Z\-]+):?\s*(.*)")
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("BEGIN"):
            m = head.match(line)
            attempt += 1
            ptype = m.group(1).strip() if m else "UNKNOWN"
            detail = (m.group(2).strip() if m else "")
            continue
        if line.startswith("END"):
            ptype = None
            continue
        if ptype is None:
            continue
        parts = line.split(",")
        rows.append([attempt, ptype, detail, *parts])
    pat = pd.DataFrame(rows, columns=["attempt_id", "pattern_type", "pattern_detail", *_COLS])
    pat["ts"] = pd.to_datetime(pat["ts"], format="%Y/%m/%d %H:%M")
    pat["amount_paid"] = pat["amount_paid"].astype(float)
    return pat


def _account_id(bank: pd.Series, acct: pd.Series) -> pd.Series:
    return bank.str.lstrip("0").replace("", "0") + "-" + acct


def load_transactions(raw_dir: Path | None = None, cache: bool = True) -> pd.DataFrame:
    """Load, filter (Sept 1-10), normalise and pattern-annotate the transactions."""
    raw_dir = raw_dir or RAW_DIR
    cache_path = PROCESSED_DIR / "aml_transactions.parquet"
    if cache and cache_path.exists():
        return pd.read_parquet(cache_path)

    path = raw_dir / TRANS_FILE
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Run `python scripts/download_data.py` first."
        )
    df = _read_trans(path)
    df = df[(df["ts"] >= START_DATE) & (df["ts"] < END_DATE)].copy()

    df["src"] = _account_id(df["from_bank"], df["src_acct"])
    df["dst"] = _account_id(df["to_bank"], df["dst_acct"])
    df["src_bank"] = df["from_bank"].str.lstrip("0").replace("", "0")
    df["dst_bank"] = df["to_bank"].str.lstrip("0").replace("", "0")
    df["amount_paid"] = df["amount_paid"].astype(float)
    df["amount_inr"] = df["amount_paid"] * df["currency"].map(FX_TO_INR).astype(float)

    # Ground-truth laundering structure for the subset of positives that the
    # generator annotated. Join on the full raw row signature.
    pat = parse_patterns(raw_dir / PATTERN_FILE)
    key_cols = ["ts", "from_bank", "src_acct", "to_bank", "dst_acct", "amount_paid", "fmt"]
    pat_key = pat[key_cols + ["attempt_id", "pattern_type"]].drop_duplicates(key_cols)
    df = df.merge(pat_key, on=key_cols, how="left")
    df["attempt_id"] = df["attempt_id"].fillna(-1).astype(int)
    df["pattern_type"] = df["pattern_type"].fillna("")

    df = df.sort_values(["ts", "src", "dst"], kind="mergesort").reset_index(drop=True)
    df["event_id"] = np.arange(len(df), dtype=np.int64)
    df["ts_min"] = ((df["ts"] - START_DATE).dt.total_seconds() // 60).astype(np.int64)
    df["label"] = df["label"].astype(np.int8)

    out = df[[
        "event_id", "ts", "ts_min", "src", "dst", "src_bank", "dst_bank", "amount_paid",
        "currency", "currency_recv", "amount_inr", "fmt", "label", "attempt_id", "pattern_type",
    ]].rename(columns={"currency_recv": "currency_recv"})
    if cache:
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        out.to_parquet(cache_path, index=False)
    return out


def load_account_directory(raw_dir: Path | None = None) -> pd.DataFrame:
    """Bank name / entity name per account id (synthetic names from the generator)."""
    raw_dir = raw_dir or RAW_DIR
    acc = pd.read_csv(raw_dir / ACCOUNTS_FILE, dtype=str)
    acc.columns = ["bank_name", "bank_id", "account", "entity_id", "entity_name"]
    acc["account_id"] = _account_id(acc["bank_id"], acc["account"])
    return acc.drop_duplicates("account_id").set_index("account_id")


def temporal_split(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """
    Strict time-ordered split (no shuffling):
        train   : Sep 1 - Sep 6
        val_a   : Sep 7      (early stopping, ensemble weight, probability calibration)
        val_b   : Sep 8      (conformal calibration, decision thresholds)
        test    : Sep 9 - Sep 10 (reported once)
    """
    d = df["ts"]
    return {
        "train": (d < "2022-09-07").to_numpy(),
        "val_a": ((d >= "2022-09-07") & (d < "2022-09-08")).to_numpy(),
        "val_b": ((d >= "2022-09-08") & (d < "2022-09-09")).to_numpy(),
        "test": (d >= "2022-09-09").to_numpy(),
    }
