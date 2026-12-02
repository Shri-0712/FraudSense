"""
Download the IBM AMLworld HI-Small dataset into data/raw/ibm_aml/.

Dataset: Altman et al., "Realistic Synthetic Financial Transactions for
Anti-Money Laundering Models" (NeurIPS 2023 Datasets & Benchmarks),
licence CDLA-Sharing-1.0. Original: kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml
This script uses the public Hugging Face mirror so no Kaggle credentials are needed.

    python scripts/download_data.py            # ~510 MB
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "data" / "raw" / "ibm_aml"
MIRROR = "https://huggingface.co/datasets/OsamaMIT/IBM-AML-HI-Small/resolve/main/"
FILES = {  # name -> minimum plausible size in bytes
    "HI-Small_Trans.csv": 400_000_000,
    "HI-Small_Patterns.txt": 200_000,
    "HI-Small_accounts.csv": 20_000_000,
}


def fetch(name: str, min_size: int) -> None:
    out = DEST / name
    if out.exists() and out.stat().st_size >= min_size:
        print(f"  {name}: present ({out.stat().st_size / 1e6:.0f} MB)")
        return
    tmp = out.with_suffix(out.suffix + ".part")
    print(f"  {name}: downloading ...", flush=True)
    req = urllib.request.Request(MIRROR + name, headers={"User-Agent": "fraudsense-data-fetch"})
    with urllib.request.urlopen(req) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r    {done / 1e6:7.1f} / {total / 1e6:.1f} MB", end="", flush=True)
    print()
    if tmp.stat().st_size < min_size:
        tmp.unlink()
        sys.exit(f"{name}: download too small, mirror may have changed")
    tmp.rename(out)


def main() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    print(f"IBM AMLworld HI-Small -> {DEST}")
    for name, size in FILES.items():
        fetch(name, size)
    print("Done. Next: python scripts/train_models.py && python scripts/build_database.py")


if __name__ == "__main__":
    main()
