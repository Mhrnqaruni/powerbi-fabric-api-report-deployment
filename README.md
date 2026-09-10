# Fabric Report Deployer

**Version-controlled Power BI reports, with a deployment plan you can inspect.**

A focused Python CLI for validating, building, planning, deploying, and verifying
**enhanced PBIR** report definitions through the Microsoft Fabric REST API.
Updates use exact report IDs, retain a private backup, and have an explicit
report-definition recovery workflow.

[Quick start](#quick-start) · [Architecture](docs/ARCHITECTURE.md) ·
[Live walkthrough](docs/LIVE_VALIDATION.md) · [Recovery](docs/OPERATIONS.md) ·
[Verification evidence](docs/VERIFICATION.md)

> **Status: 0.1.0rc3 — public release candidate.** Offline tests, deterministic
> example generation, and package checks are documented below. Power BI Desktop
> opening, live Fabric deployment, and rendered visuals have not been verified.
> This is a portfolio/reference implementation, not a production certification.

## Why this project exists

Report deployment involves more than sending JSON. A useful workflow identifies
exactly what will change, validates its target, handles asynchronous operations,
and preserves enough evidence to recover from a lost response.

This project implements that workflow for a deliberately narrow report profile.
It complements, rather than replaces, Microsoft's
[Fabric CLI](https://learn.microsoft.com/en-us/rest/api/fabric/articles/fabric-command-line-interface)
and [fabric-cicd](https://github.com/microsoft/fabric-cicd).
See the [architecture decision](docs/adr/0001-scope-and-tradeoffs.md) for scope and tradeoffs.

## Capabilities

| Capability | What the tool does |
|---|---|
| Offline validation | Checks supported PBIR paths, page/visual identities, geometry, and declared column/measure references. |
| Deterministic build | Produces canonical JSON and base64 definition parts with stable fingerprints. |
| Upstream schema validation | Explicitly downloads a Microsoft schema snapshot, then validates offline against its hash-checked cache. |
| Plan-first deployment | Shows exact target, artifact fingerprints, file changes, and effects before a write. Offline plans cannot authorize deployment. |
| Exact targeting | Updates require a report ID. Names are only an additional assertion or a creation-collision check. |
| Failure handling | Supports pagination, bounded read retries, `Retry-After`, operation polling, and uncertain write outcomes without blind write retries. |
| Recovery | Saves pre-update report definitions, records private journals, verifies results, and supports explicit same-report restoration. |

**Not included:** data ingestion or refresh, semantic-model deployment, push-model
creation, implicit rebinding, metadata/label changes, deletion, custom visuals,
bookmarks/mobile layouts, or universal tenant/PBIR support. The CLI accepts only
`test` and `development` environment labels. **Those labels are operator assertions;
they do not detect whether a workspace actually contains production resources.**

## Quick start

Requires **Python 3.11–3.13**. No Microsoft account is needed for this offline path.
Run from the repository root:

```bash
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e .

fabric-report validate --source examples/Synthetic.Report --contract examples/model-contract.json
fabric-report build --source examples/Synthetic.Report --contract examples/model-contract.json --out .fabric-report/build.json
fabric-report plan --source examples/Synthetic.Report --contract examples/model-contract.json --out .fabric-report/offline-plan.json
```

The core has **no third-party runtime dependencies**. Running `fabric-report`
without a subcommand prints help and does nothing else.
`python -m fabric_report_deployer` is the equivalent module entry point.
Outputs are never silently overwritten; use a new output filename on repeated runs.

The example has **120 deterministic synthetic records, three pages, nine visuals,
and 17 report parts**. Its semantic model embeds the generated data in an M literal
table, so no market-data download or local-file gateway is required. The CSV is a
reproducibility fixture, not a live feed. [Data definitions and expected values](docs/DATA.md)
explain the sample. These are demonstrations, not investment analytics.

### Validate against Microsoft's schemas

The acquisition step requires internet access but no Microsoft credentials:

```bash
python -m pip install -e ".[schema]"
fabric-report schemas fetch --source examples/Synthetic.Report --out .schema-cache
fabric-report validate --source examples/Synthetic.Report --contract examples/model-contract.json --schema-cache .schema-cache
```

Retain and review the cache manifest. Validation performs no downloads. A checksum
checks consistency with that manifest; it does not authenticate the publisher or
prove that a report renders. Without a cache, validation reports
`structural-and-contract`, not full Microsoft schema validation.

## Local tests and package checks

```bash
python -m pip install -e ".[dev]"
python scripts/verify_local.py

# Optional installed lint/type tools and an explicitly online vulnerability audit:
python -m pip install -e ".[quality]"
python scripts/verify_local.py --quality --audit
```

The default runner checks source policy, the generated example, offline tests with
coverage, package builds, and wheel contents. Reports go into ignored
`.fabric-report/checks/`. The final review recorded **273 passing offline tests**;
see [the exact verification record](docs/VERIFICATION.md) and
[the issues repaired](docs/FINAL_REVIEW.md). There are **no GitHub Actions workflows**.

Tests use simulated API responses and no cloud credentials. The development pin is
pytest 9.0.3, but this review environment had 9.0.2 and could not download packages.
Final lint/type checks and a fresh dependency audit remain explicitly unverified.
Do not treat an unavailable check as a passing one.

## Live deployment workflow

First follow [the disposable-workspace walkthrough](docs/LIVE_VALIDATION.md).
Publish the example's semantic model using a compatible Power BI Desktop
installation and record its model ID. The CLI does not provision cloud resources
other than the explicitly requested report.

Copy `examples/target.example.json` to `.fabric-report/target.json`, replace the
placeholders with your own IDs, and select the intended development/test workspace.
The placeholders deliberately fail validation. Keep this configuration private.

```bash
az login --tenant YOUR_TENANT_ID --allow-no-subscriptions
fabric-report plan --source examples/Synthetic.Report --contract examples/model-contract.json --schema-cache .schema-cache --target .fabric-report/target.json --online --out .fabric-report/online-plan.json

# Review the plan, then use its exact plan_sha256:
fabric-report deploy --source examples/Synthetic.Report --contract examples/model-contract.json --schema-cache .schema-cache --target .fabric-report/target.json --plan .fabric-report/online-plan.json --confirm REVIEWED_PLAN_SHA256 --expected-workspace YOUR_WORKSPACE_ID --allow-create
```

An online plan performs non-mutating reads, including definition-retrieval **POST**
operations. Deployment validates the plan again after preflight and, after token
acquisition, immediately before request dispatch. Approval expires after 30 minutes;
network activity does not extend it. This is a client-side check, not a server-side
transaction or a guarantee about when the service accepts a request.

After creation, save the returned `report_id` in the private target configuration.
Future updates address that exact report and do not require `--allow-create`.
Changes in the report, target, source, schema snapshot, or model's field contract
require a fresh plan. The model fingerprint covers column names/types and measure
names—not DAX expressions, data, relationships, or access policies.

```mermaid
flowchart LR
    A[PBIR source and model contract] --> B[Validate and build]
    B --> C[Online non-mutating plan]
    C --> D[Confirmation and drift checks]
    D --> E[Private backup and journal]
    E --> F[Create or update]
    F --> G[Poll and verify definition]
    E -. recovery .-> H[Explicit restore]
```

## Recovery and safety boundaries

**Do not repeat a write after a timeout.** It may have succeeded remotely. Preserve
its journal and reconcile using the recorded operation handle. A matching report
snapshot alone does not prove that an older asynchronous write has finished.
Without a handle, operator attestation requires separate service-side investigation;
it is recorded as attestation, not API proof. See [recovery commands](docs/OPERATIONS.md).

Local locks serialize operations sharing the same state directory. Corrupt journals
block deployment rather than being ignored. Neither safeguard prevents another
computer or a browser session from racing a deployment.

A verified definition means the supported artifact and semantic-model binding match.
It does not establish DAX correctness, successful model refresh, visual rendering,
accessibility, or correct business results. Restoration is **report-definition-only**:
not model data, labels, permissions, or whole-environment rollback.

## Repository structure

```text
src/fabric_report_deployer/  CLI, artifacts, contracts, auth, HTTP, deployment, state validation
examples/                   Synthetic PBIP/PBIR/model, CSV, field contract, target template
scripts/                    Example generator, local checks, build and opt-in smoke helper
tests/                      Offline unit, API-contract, recovery and adversarial regressions
docs/                       Architecture, operations, security, compatibility and evidence
.github/                    Issue and pull-request templates only
```

[Authentication](docs/AUTHENTICATION.md) · [Compatibility](docs/COMPATIBILITY.md) ·
[Security model](docs/SECURITY_MODEL.md) · [Migration](docs/MIGRATION.md) ·
[Release checklist](docs/RELEASE_CHECKLIST.md) · [Contributing](CONTRIBUTING.md)

## License and security

Original code, documentation, and synthetic fixtures use the [MIT License](LICENSE).
Microsoft schemas are acquired separately and retain their own terms; see
[third-party notices](THIRD_PARTY_NOTICES.md). Report vulnerabilities privately as
described in [SECURITY.md](SECURITY.md). Never include tokens, private definitions,
plans, or run journals in public issues.

This branch replaces the old PBIX/PBIR-Legacy experiment in the current tree.
It does **not** erase the previously published dataset, resource identifiers, or
commit metadata from Git history. The owner's separate history/data decision is
recorded in [migration guidance](docs/MIGRATION.md).
