# Verification record

## Candidate status — 2026-09-10

This is a tested **offline release candidate**, not an attestation of production safety or a completed cloud deployment. The initial implementation was checked in a network-restricted Linux environment. The original reviewed base is `e04d3d4de627fe258121d3fcaa792c220c4e4b93`; the actual GitHub candidate commit is assigned when staged.

| Check | Observed result |
|---|---|
| Local runtime | Python 3.13.5 on Linux |
| Offline tests | **148 passed**, including API-contract doubles, failure/recovery, CLI, schema-cache integrity, and transport tests |
| Coverage | 88.73% statements; 77.29% branches; 85.45% combined coverage score (coverage.py) |
| Synthetic example | Generator check passed; 120 rows, 3 pages, 9 visuals, 17 report parts |
| Offline commands | Validate/build/offline-plan run without Azure/Fabric credentials |
| Distribution | Wheel and source distribution built with setuptools 82.0.1; wheel contents inspected |
| Isolated wheel install | Installed without fetching dependencies; CLI help/version and structural example validation passed |
| Repository policy | Source syntax, prohibited files, limited credential patterns, documentation links, and action pins checked by `scripts/check_repository.py` |
| Upstream schema graph | **Not established locally**: outbound container DNS/downloads were unavailable. Dedicated CI job configured; use its actual result |
| Ruff/mypy/dependency audit | **Not executed locally**: tools could not be downloaded. Pinned CI checks configured; their actual results are required |
| GitHub multi-platform CI | Workflow configured; do not infer success before inspecting the exact candidate run |
| Dedicated history-aware secret scan | Gitleaks CI configured; not executed by the local lightweight checker |
| Power BI Desktop opening/model refresh | **Not run** |
| Fabric create/update/verify/restore | **Not run against a real tenant**; exercised only through offline contract doubles |
| Rendered visuals / numeric result validation | **Not run**; manual checklist provided |
| Azure identity/tenant/workspace changes | None performed |
| Default-branch merge/history rewrite/release | Not part of this implementation |

The coverage metrics are descriptive, not proof of correctness. The unit suite blocks network connections; tiny schemas used in unit tests are explicitly test doubles and must not be confused with official-schema validation.

## Reproduce

```bash
python -m pip install -e ".[dev]"
python -m pytest --cov=fabric_report_deployer --cov-report=term-missing --cov-report=json
python scripts/generate_example.py --check
python scripts/check_repository.py
python scripts/build_distribution.py
python scripts/check_repository.py --wheel dist/fabric_report_deployer-0.1.0rc1-py3-none-any.whl
```

Use a fresh virtual environment to install the resulting wheel and run the README's offline commands. For quality checks install `.[quality]`, then run `python -m ruff check src tests scripts`, `python -m mypy`, and `python -m pip_audit --local --skip-editable`.

## Evidence discipline

The final handoff archive includes a machine-readable file inventory/checksums and the actual local test report. Do not edit this document to say a pending check passed without running it against the final source. A future live summary should record exact candidate SHA, schema manifest SHA, environment/Desktop versions, each API lifecycle result, actual visual checks, and cleanup.

Full original Git mirroring failed in the network-restricted execution environment. No existing branch history was rewritten; a new review branch stages the work. Owners must create/verify their own private backup before merging or making any later all-ref/history changes. See `MIGRATION.md`.
