# Fabric Report Deployer

**Review the change. Confirm the target. Deploy the report. Verify the result.**

A focused Python CLI for version-controlled **enhanced PBIR** reports. Build and validate locally, review an explicit deployment plan, then create or update an exact report through the Microsoft Fabric REST API—with pre-update backups and a documented recovery path.

[Quick start](#quick-start-no-microsoft-account-needed) · [Live walkthrough](docs/LIVE_VALIDATION.md) · [Architecture](docs/ARCHITECTURE.md) · [Safety model](docs/SECURITY_MODEL.md) · [Compatibility](docs/COMPATIBILITY.md)

> **Release candidate, not a production certification.** Local tests exercise deterministic builds, API-contract doubles, deployment guards, and recovery. Cloud acceptance, Power BI Desktop opening, and visual rendering require the separately authorized walkthrough. See [verification evidence](docs/VERIFICATION.md) for what has—and has not—been run. Production targets are deliberately rejected in this release.

## Why this exists

A report definition belongs in a reviewable change, not an opaque deployment session. This project explores a narrow, explicit report-delivery workflow: identify the intended report, detect drift, retain its previous definition, handle asynchronous API operations, and verify what the service stored.

It is **not** a replacement for Microsoft's [Fabric CLI](https://learn.microsoft.com/en-us/rest/api/fabric/articles/fabric-command-line-interface) or [fabric-cicd](https://github.com/microsoft/fabric-cicd). Its contribution is the small, inspectable safety workflow and its failure-path tests. [Design decisions](docs/adr/0001-scope-and-tradeoffs.md) explain the tradeoffs.

## What is included

| Capability | Behavior |
|---|---|
| Offline validation and build | Enhanced PBIR structure, paths, page/visual identities, field contracts, and deterministic JSON/base64 parts. No login or cloud calls. |
| Upstream schema validation | Explicitly acquire a Microsoft schema snapshot; subsequently validate offline against its hash-checked contents. Required for online plans and deployment. |
| Plan-first deployment | Bind to an explicit semantic-model ID; review file-level changes, target, fingerprints, and effects. Offline plans cannot authorize cloud changes. |
| Exact targeting | Updates require a report ID. Names are only a collision guard for creation. Tenant and workspace are explicitly selected. |
| Failure-aware API client | Bounded read retries, pagination, `Retry-After`, LRO polling, no cross-host redirects, and no blind write retries. |
| Recovery | Save the previous report definition before updating; verify after writing; restore using an explicitly confirmed backup and current-target fingerprint. |
| Reproducible example | Three report pages, nine visuals, a self-contained synthetic semantic model, and 120 generated daily records. No third-party market data. |

**Intentionally excluded:** data ingestion/refresh, push-model creation, production deployments, implicit rebinding, report metadata/label changes, arbitrary custom visuals, unattended deletion, and universal PBIR compatibility. See the [support boundary](docs/COMPATIBILITY.md).

## Quick start: no Microsoft account needed

Requires **Python 3.11–3.13**. These commands work from the repository root. A virtual environment is recommended; activate it using your platform's normal command.

```bash
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e .

fabric-report validate --source examples/Synthetic.Report --contract examples/model-contract.json
fabric-report build --source examples/Synthetic.Report --contract examples/model-contract.json --out .fabric-report/build.json
fabric-report plan --source examples/Synthetic.Report --contract examples/model-contract.json --out .fabric-report/offline-plan.json
```

The core has **no third-party runtime dependencies**. `validate` reports `structural-and-contract` unless a schema cache is supplied. It does not claim to prove Microsoft acceptance or visual rendering. Output files are never silently overwritten; select a new filename on subsequent runs.

Running `fabric-report` without a command shows help and does nothing else. `python -m fabric_report_deployer` is equivalent to the installed command.

### Full Microsoft schema validation

This acquisition step needs internet access but **no Microsoft account**. Review and retain the resulting manifest as a dependency snapshot.

```bash
python -m pip install -e ".[schema]"
fabric-report schemas fetch --source examples/Synthetic.Report --out .schema-cache
fabric-report validate --source examples/Synthetic.Report --contract examples/model-contract.json --schema-cache .schema-cache
```

Validation itself performs no downloads. Schemas and recursive references are restricted to Microsoft's schema namespace; cache hashes detect changes relative to the manifest. A hash does not prove publisher identity. A new schema snapshot requires a new cache directory and a new plan.

### Run the test suite

```bash
python -m pip install -e ".[dev]"
python scripts/verify_local.py

# Optional: lint, type checking, and an online dependency audit in this virtual environment.
python -m pip install -e ".[quality]"
python scripts/verify_local.py --quality --audit
```

The default local command checks repository hygiene, regenerates the example in check mode, runs the offline tests with a coverage floor, builds the package, and inspects the wheel. It writes the actual results to a private `.fabric-report/checks/` directory. Tests use simulated APIs and no cloud credentials. They are not live integration evidence.

**GitHub Actions are not required or included.** Checks are run locally before pushing. `--audit` explicitly enables network access to vulnerability services; a failed or unavailable audit is not silently reported as passed. See [the verification record](docs/VERIFICATION.md) for the exact checks performed.

## Deploy to a disposable workspace

Read [the complete walkthrough](docs/LIVE_VALIDATION.md) before sending a cloud write. The CLI deliberately does not provision a tenant, workspace, or semantic model.

1. Open `examples/Synthetic.pbip` in a compatible Power BI Desktop installation and publish its model to a **disposable** workspace. Record the Desktop version, load/refresh result, and model ID. This is an owner-run validation step, not a pre-verified claim.
2. Copy `examples/target.example.json` to `.fabric-report/target.json`, replace the placeholders with your own IDs, and select `test` or `development`. The placeholders fail validation; they are not live resources.
3. Sign in with Azure CLI to the explicit tenant, acquire schemas, and create an online plan. The plan performs non-mutating API operations; some definition reads use HTTP **POST**.
4. Review the target, plan hash, diffs, permissions, and effects. An actual deployment requires the exact plan hash and expected workspace; creation additionally requires `--allow-create`.

```bash
az login --tenant YOUR_TENANT_ID --allow-no-subscriptions
fabric-report plan --source examples/Synthetic.Report --contract examples/model-contract.json --schema-cache .schema-cache --target .fabric-report/target.json --online --out .fabric-report/online-plan.json

# Copy the exact plan_sha256 from the reviewed plan.
fabric-report deploy --source examples/Synthetic.Report --contract examples/model-contract.json --schema-cache .schema-cache --target .fabric-report/target.json --plan .fabric-report/online-plan.json --confirm REVIEWED_PLAN_SHA256 --expected-workspace YOUR_WORKSPACE_ID --allow-create
```

After creation, save the returned `report_id` in the private target configuration. Future operations then address that exact report. Plans expire after 30 minutes and become invalid when source, contract, schema snapshot, target, report definition, or model metadata changes.

**Do not repeat a write after a timeout.** Preserve `.fabric-report/runs/`, inspect its journal, and use [reconciliation or restoration](docs/OPERATIONS.md). A response can be lost after the service accepted a change.

## Workflow and guarantees

```mermaid
flowchart LR
    A[PBIR source + model contract] --> B[Offline validation and build]
    B --> C[Online read-only plan]
    C --> D[Exact confirmation + drift checks]
    D --> E[Private backup and journal]
    E --> F[Create or update definition]
    F --> G[Poll operation and verify definition]
    G --> H[Record verified result]
    E -. recovery .-> I[Explicit restore]
```

These are **client-side safeguards**, not a distributed transaction. The lock serializes deployment, restore, and reconciliation operations sharing the same private state directory. Restore refuses to write over an unresolved operation without first establishing its completion. Another machine, the browser, or a different deployment tool can still race a deployment. Definitions are compared after canonical JSON normalization and semantic-model identity normalization; unexplained service changes fail verification instead of being hidden.

A verified definition means the selected API artifact and binding match. It does **not** mean DAX executes correctly, all rows refreshed, every visual renders, accessibility was reviewed, or labels/permissions were backed up.

## Example: synthetic prices, not investment analytics

The example separates the deployment exercise from market-data licensing. Its model embeds a small original M literal table, so the demo does not require a local-file gateway or external data download. The separately included CSV is a reproducibility fixture, not a live data source.

| Page | Contents |
|---|---|
| Price overview | Daily close and volume charts |
| Returns and range | Fractional daily return and high–low range charts |
| Sample summary | Highest/lowest closing price, best/worst return, and full sample trend |

The generator uses fixed identities and a fixed seed. Labels describe the **sample** correctly: a range is not claimed to be a volatility estimator, and closing-price extrema are not called all-time intraday highs/lows. See [data provenance and expected values](docs/DATA.md).

No rendering screenshot is fabricated or presented as proof. Add sanitized screenshots only after completing the live visual checklist.

## Repository map

```text
src/fabric_report_deployer/   CLI, artifacts, contracts, auth, API client, orchestration
examples/                    Synthetic PBIP/PBIR/model, CSV, contract, config template
scripts/                     Reproducibility, repository checks, and opt-in smoke test
tests/                       Offline unit and API-contract/failure tests
docs/                        Architecture, operations, security, research, evidence
.github/                     Issue and pull-request templates; no Actions workflows
```

## Documentation

[Architecture](docs/ARCHITECTURE.md), [API/identity requirements](docs/AUTHENTICATION.md), [operations and recovery](docs/OPERATIONS.md), [live validation](docs/LIVE_VALIDATION.md), [security model](docs/SECURITY_MODEL.md), [compatibility](docs/COMPATIBILITY.md), [data](docs/DATA.md), [research and implementation plan](docs/RESEARCH_AND_PLAN.md), [migration](docs/MIGRATION.md), and [verification](docs/VERIFICATION.md).

## Contributing and security

Small, tested changes are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Report suspected vulnerabilities privately using the instructions in [SECURITY.md](SECURITY.md); never paste tokens, tenant-specific report definitions, or private run journals into an issue.

## License and attribution

Original code, documentation, and synthetic fixtures are distributed under the [MIT License](LICENSE). Microsoft schemas are acquired separately and retain their own terms. [Third-party notices](THIRD_PARTY_NOTICES.md) distinguish external dependencies and example assets.

This candidate replaces the earlier PBIX/PBIR-Legacy experiment in the current tree. **It does not erase previously published Git history or data copies.** See [migration and owner decisions](docs/MIGRATION.md).
