# Verification record

## Candidate status — 2026-09-10

Version **0.1.0rc2** is an offline-tested release candidate, not an attestation of
production safety or a completed Fabric deployment. GitHub Actions is deliberately
not included. All normal release checks run locally using
`python scripts/verify_local.py`.

This continuation started from branch `integration/public-readiness-20260910`,
commit `c553e2648ea2fb40f070394ad2610b5b53f55340`. Its exact source distribution
was recovered from the existing build artifact because outbound container DNS
prevented a Git clone. This is a reconstructed candidate snapshot, **not a claim
that a fresh clone or fresh dependency resolution succeeded**. The final PR
identifies the pushed candidate commit.

| Check | Observed result for this continuation |
|---|---|
| Runtime | Python 3.13.5 on Linux |
| Offline tests | **174 passed**; tests block network access and exercise contract doubles, recovery, CLI, transport, schema-cache integrity, and repository policy |
| Coverage | 88.93% statements; 77.63% branches; 85.70% combined coverage.py score |
| Synthetic example | Generator check passed: 120 rows, 3 pages, 9 visuals, 17 report parts |
| Offline commands | Validate, build, and offline plan passed without Azure/Fabric credentials |
| Distribution | Version 0.1.0rc2 wheel and source distribution built with setuptools 82.0.1; wheel policy passed |
| Isolated wheel install | Installed without dependencies in a separate virtual environment; help, validate, build, and offline plan passed |
| Local release runner | Repository policy, deterministic example, offline tests, packaging, and wheel policy passed |
| Source hygiene | Current-tree Python syntax, prohibited files, limited credential patterns, and local Markdown links passed; not an all-history or comprehensive secret audit |
| Final Ruff/mypy run | Not run locally: these tools are unavailable in this network-restricted environment |
| Patched development environment audit | Not rerun: see the dependency note below |
| Power BI Desktop opening/model refresh | **Not run** |
| Real Fabric create/update/verify/restore | **Not run**; only exercised through offline contract doubles |
| Rendered visuals / actual numeric outputs | **Not verified**; use [live validation](LIVE_VALIDATION.md) |
| Tenant/workspace mutation | None |
| Default-branch merge, history rewrite, release publication | None |

Coverage is descriptive, not proof of correctness. The schema unit tests use
explicit test doubles; they are not a substitute for Microsoft schema validation.

## Existing evidence, not a new rc2 certification

The earlier GitHub run
[34449029300](https://github.com/Mhrnqaruni/powerbi-fabric-api-report-deployment/actions/runs/34449029300)
was inspected for **c553e264** before its workflow was removed. It recorded:

- Passing 148-test jobs on Linux and Windows, Python 3.11, 3.12, and 3.13.
- Passing Ruff, mypy, packaging, upstream Microsoft schema validation, and the
  configured Gitleaks job.
- A **failed dependency audit** identifying `PYSEC-2026-1845` /
  `CVE-2025-71176` in the pinned test dependency `pytest 9.0.2`.

These are historical results for that earlier commit, not claims that all the
same checks passed on rc2. Gitleaks job success does not establish that every
historical identifier, private email, or data-licensing issue has been removed.

## Dependency correction and remaining check

The development requirement now pins **pytest 9.0.3**, whose
[official changelog](https://docs.pytest.org/en/stable/changelog.html#pytest-9-0-3-2026-04-07)
records the temporary-directory security fix. No advisory was suppressed.

This environment still had pytest 9.0.2 installed and could not download the
patched version. The 174-test result therefore used that installed version in an
isolated workspace; the local runner additionally assigns a private per-run
`--basetemp`. This is not a substitute for installing the patched development
dependency. The next connected-machine check is a fresh virtual environment with
`.[dev,quality]`, followed by the local runner with `--quality --audit`.
The package itself declares no third-party runtime dependencies; schema and
quality tools are optional dependencies with their own dependency trees.

## Reproduce locally

```bash
python -m venv .venv
# Activate .venv using the command for your operating system.
python -m pip install -e ".[dev,quality]"
python scripts/verify_local.py --quality --audit
```

The audit explicitly contacts vulnerability services; ordinary local checks do
not need cloud credentials. Reports remain in ignored `.fabric-report/checks/`.
For a Git checkout, also run `python scripts/check_repository.py --tracked` and
review the actual staged diff. That option inspects tracked working-tree paths,
not staged blob contents. Use a dedicated history-aware scanner separately.

To validate against Microsoft's public schemas, follow
[compatibility](COMPATIBILITY.md). Fetch schemas explicitly, retain the manifest,
and validate using the local cache. Then follow the separately authorized
[disposable-workspace lifecycle](LIVE_VALIDATION.md).

## History and evidence boundaries

The final source ZIP excludes Git history, local credentials, deployment journals,
backups, and test caches. Normal forward commits remove the old dataset and
identifiers from the candidate tree, **not from earlier commits, other branches,
or external copies**. No credential revocation or history rewrite is claimed.
See [migration](MIGRATION.md) for the owner's separate history decision.

Do not turn a pending check into a passing badge. A future live record should
identify its exact commit, Desktop and schema versions, API lifecycle results,
rendered visuals, data checks, recovery behavior, and cleanup.
