# Verification record

## Current candidate: 0.1.0rc3

Review finalized on **2026-09-11**. This record separates executed local checks
from unverified cloud and release requirements. PR #1 records the published
commit and tree; [the final review](FINAL_REVIEW.md) maps defects to repairs.
No GitHub Actions workflow or Dependabot configuration is included.

## Checks actually executed

| Check | Observed result |
|---|---|
| Runtime | Python **3.13.5**, Linux |
| Recovered rc3 baseline | Exact tree `77de295446d64a6cad1257973009ff64749d75f5`; **229 tests passed** before further changes |
| Final offline suite | **273 passed**, including 44 additional final-review cases |
| Statement coverage | **90.50%**: 1,333 / 1,473 executable statements |
| Branch coverage | **81.39%**: 516 / 634 branches |
| Combined coverage.py score | **87.76%**; the local runner's 80% floor passed |
| Synthetic fixture | Generator check passed: 120 records, three pages, nine visuals, 17 report parts |
| Source policy | Python syntax, prohibited files, limited credential patterns, and local Markdown links passed |
| Packaging | rc3 wheel and source distribution built; wheel-content policy passed |
| Isolated wheel smoke | No-dependency install in a separate virtual environment; installed help, validate, build, and offline plan passed |
| Local release runner | All five default phases passed: source policy, generator, tests, build, wheel policy |

The test suite blocks external network requests and uses simulated APIs and
controlled schema fixtures. Coverage measures executed paths; it is not a
security proof, exhaustive bug search, or evidence that report visuals render.
These tests were run during this review, not merely copied from earlier PR text.

## Environment and reproducibility limitations

The working source was reconstructed from the previous rc2 source ZIP plus
GitHub-fetched repair files. It was byte-matched to the recovered rc3 Git tree
before editing. Container DNS prevented a fresh Git clone or new package
installation. A separate installed-wheel smoke test does not establish that a
fresh dependency resolution or fresh Git clone succeeded.

Installed test tools were pytest **9.0.2**, pytest-cov **7.0.0**, coverage
**7.13.3**, jsonschema **4.26.0**, referencing **0.37.0**, and setuptools
**82.0.1**. The declared development pin is patched **pytest 9.0.3**; network
restrictions prevented replacing the installed test runner. Tests used private
per-run temporary directories, but that is not a substitute for the patched
version. No vulnerability advisory was suppressed.

The core package has no third-party runtime dependencies. Optional schema,
quality, and test tools have their own transitive dependency trees. Direct pins
are not a complete transitive lock or a current vulnerability audit.

## Not executed or not established

| Check | Status |
|---|---|
| Final Ruff and mypy | Not available in the local environment; no passing claim |
| Fresh development install and dependency audit | Blocked by network restrictions; no passing claim |
| Fresh upstream Microsoft schema validation | Not rerun for this final candidate |
| Windows / other Python versions for final candidate | Not rerun; earlier results are not transferred to this SHA |
| Power BI Desktop open and model refresh | Not executed |
| Real Fabric create/update/verify/no-op/restore | Not executed |
| Rendered visuals, DAX behavior, numeric results in the service | Not verified |
| Dedicated all-ref/history secret and data-rights review | Not completed |
| Default-branch merge, history rewrite, release publication | Not performed |
| Tenant/workspace mutation | None |

An earlier GitHub run at `c553e264` recorded passing platform, schema, lint,
type, and configured scanner jobs, plus a failed pytest dependency audit. Those
are historical results only; they are not a final-candidate certification.
The workflow has been removed at the owner's request.

## Reproduce locally

```bash
python -m venv .venv
# Activate .venv using your operating system's normal command.
python -m pip install -e ".[dev,quality]"
python scripts/verify_local.py --quality --audit
```

Ordinary checks require no Microsoft credentials. `--audit` explicitly contacts
vulnerability services. Logs remain under ignored `.fabric-report/checks/`.
In a Git checkout also run `python scripts/check_repository.py --tracked` and
review the staged diff. That option checks tracked working-tree paths, not the
staged blob contents and not Git history. Use a dedicated history scanner for
historical review.

Acquire and validate the official schema snapshot using
[the compatibility procedure](COMPATIBILITY.md). Only after separate approval,
execute [the disposable-workspace walkthrough](LIVE_VALIDATION.md), recording
the exact commit, Desktop version, schema manifest, lifecycle stages, rendered
results, and cleanup. Do not replace missing evidence with a passing badge.

## Public evidence and history

The source ZIP excludes Git history, credentials, local state, backups, and
caches. Removing old files in a forward commit does not remove earlier CSV
records, resource IDs, author email, other refs, or external copies. The source
policy check is deliberately described as limited, not secret-free certification.
See [migration](MIGRATION.md) for the separate owner decision.
