# Contributing

## Development

Use Python 3.11–3.13 in an isolated virtual environment:

```bash
python -m pip install -e ".[dev]"
python -m pytest --cov=fabric_report_deployer --cov-report=term-missing
python scripts/generate_example.py --check
python scripts/check_repository.py
```

`src/` contains the installable package; `tests/` contains offline tests. All unit tests block network access. Keep imports free of authentication, filesystem writes, and HTTP calls. Use dependency-injected clients/transports for API tests. A failed mutation's outcome must not be silently inferred from a missing response.

## Contribution scope

Open a focused branch and pull request. Include the problem, supported behavior, failure-path tests, privacy impact, documentation changes, and any new API assumptions with official references and review date. Use the PR template. Do not add blanket support claims or change tests merely to hide incompatible server behavior.

Generated example files are source-controlled. Modify `scripts/generate_example.py`, regenerate, and include the resulting diff. The check must be byte-for-byte reproducible across supported Python versions. Do not add real market records, tenant metadata, screenshots with private filter values, or raw API transcripts.

## Validation levels

1. Offline structural/contract tests.
2. Full upstream schema validation using a retained Microsoft-schema snapshot.
3. An explicitly authorized disposable-workspace lifecycle run.
4. Manual Desktop/service rendering and analytical-value checks.

A mock response or successful schema check is not a substitute for levels 3 or 4. Do not update the evidence file to say "passed" without recording the exact candidate and actual execution.

## Changes to safety boundaries

Changes to endpoint allowlists, authentication, retries, target selection, journal states, recovery, file loading, or local check permissions need a dedicated safety explanation. New mutation types are out of scope until separately designed and tested. Never relax unknown-outcome handling just to make retries more convenient.

## Maintainer checklist

Before merging, review the diff and generated files, run local checks against the exact candidate, verify data/asset rights, and follow `docs/RELEASE_CHECKLIST.md`. Configure branch protection and review requirements in GitHub separately. GitHub Actions are intentionally not included. This repository does not automatically change account settings, publish packages, or deploy on every push.

Be respectful and constructive. Discuss the work, not personal characteristics, and do not post another contributor's private information.
