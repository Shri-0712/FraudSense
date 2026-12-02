# Dataset: IBM AMLworld HI-Small

**Source.** Altman et al., *Realistic Synthetic Financial Transactions for Anti-Money Laundering
Models*, NeurIPS 2023 Datasets & Benchmarks. Licence CDLA-Sharing-1.0. Downloaded by
`scripts/download_data.py` from the public Hugging Face mirror `OsamaMIT/IBM-AML-HI-Small`.

## Why this dataset

FraudSense claims that *relationships between accounts* (mule rings, fan-in collection,
rapid pass-through) carry signal a per-transaction model misses. That needs a dataset with:

| Need | PaySim (used by the old prototype) | IBM AMLworld HI-Small |
|---|---|---|
| Account-to-account payments forming a real graph | Mostly one-off customer → merchant flows | 515k accounts, 1.0M directed account pairs |
| Laundering labels | Fraud labels tied to one transaction type | 4,522 laundering payments in 1–10 Sept |
| Ground-truth laundering *patterns* | None | 364 attempts labelled CYCLE, FAN-IN/OUT, SCATTER-GATHER, GATHER-SCATTER, STACK, BIPARTITE, RANDOM |
| Size | — | 5.08 M payments used (well above the 7,000 minimum) |
| Bank / currency / payment format | No | 30k banks, 15 currencies, 7 formats (ACH, Wire, Cheque …) |

The labelled patterns let the project test its graph and pattern claims directly, not only its
classification metrics.

## Preparation (`src/fraudsense/aml/data.py`)

- **Window.** 1–10 Sept 2022. Sept 11–18 hold ~1,100 rows that are almost all laundering, an
  artefact at the end of the generator run. Keeping them would let a model learn "late date ⇒
  laundering", so they are excluded.
- **Account ID** = `bank-account`, because a few raw account numbers occur at more than one bank.
- **Amounts** are converted to INR at fixed, approximate Sept-2022 reference rates so the ₹50,000
  supervisor rule and all displays share one unit. The model sees log-scaled INR.
- **Splits** are by time, so no information from the future is used:

| Split | Dates | Payments | Laundering | Used for |
|---|---|---|---|---|
| train | 1–6 Sept | 3,248,921 | 2,530 | fitting |
| val_a | 7 Sept | 482,751 | 497 | early stopping, ensemble weight, calibration |
| val_b | 8 Sept | 482,773 | 539 | conformal calibration (with val_a), hold threshold |
| test | 9–10 Sept | 862,792 | 956 | reported results only |

## Known properties worth stating

- 54 % of payments are ≥ ₹50,000, so a rule of "always challenge ≥ ₹50k" would challenge half of
  all traffic. ₹50k is therefore used only as the supervisor gate for releasing a hold.
- ACH carries most laundering (0.58 % of ACH payments vs 0.078 % overall), so payment format is a
  strong single signal. Reasons report it as such.
- 371 test-day laundering payments have no pattern annotation. The model holds 45 % of those,
  against 91–100 % for annotated pattern types.
- The data is synthetic. Results describe performance on this generator, not on any real bank.
