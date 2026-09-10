# Synthetic data and example model

## Provenance and rights

All 120 records are produced by the original `scripts/generate_example.py` using Python's deterministic `random.Random(20260910)` instance and integer-cent arithmetic. No downloaded market record or third-party pricing feed is used. The CSV, generator, theme, and example artifacts use the project's MIT License.

Run `python scripts/generate_example.py --check` to compare every generated file with the committed version. `examples/data/manifest.json` records the CSV checksum, seed, row count, date range, and expected KPI values. This is a demonstration dataset, not investment advice or an empirically valid model of a traded security.

## Contract

| Field | Meaning | Policy |
|---|---|---|
| Date | Synthetic session label, 2025-01-06 through 2025-06-20 | 120 strictly increasing weekdays; no exchange-holiday calendar; midnight date, no timezone conversion claim |
| Open/High/Low/Close | Generated daily OHLC prices | Positive numeric values, cents; Low <= Open/Close <= High |
| Volume | Generated daily units | Positive integer; no real traded volume |
| Return | Close / prior Close - 1 | Fraction, not percentage points; first row is null because prior close is absent |
| Range | High - Low | Absolute daily range, not a volatility estimator |

There are no corporate actions, adjusted/unadjusted-price ambiguities, missing sessions, or intraday ordering assumptions because the data is synthetic and already daily. These simplifications must not be generalized to real financial records.

## Reproducibility checks

Expected closing-price extrema are 118.04 and 98.02; total volume is 70,301,073. The data manifest is the machine-readable source of these expectations. Tests also validate OHLC inequalities, monotonic dates, row count, and the null first return.

The semantic model embeds the same rows in an M `#table` literal inside `model.bim`. The CSV is included for transparency and tests; the model does not read a local CSV path. Eight explicit DAX measures drive the nine visuals. The model contract declares eight columns and eight measures and is checked against report references.

## Required manual checks

Open/refresh the PBIP in Power BI Desktop, verify the 120 rows and numeric types, verify the cards against the manifest, and record the Desktop version. Publish only to the allowlisted disposable workspace. Verify service rendering separately; neither schema validity nor offline tests prove rendered numerical correctness.

Do not add a screenshot until it actually comes from this validated synthetic report. Remove user names, workspace identifiers, and unrelated navigation before publishing evidence.
