# Changelog

## 0.1.0rc3 — 2026-09-11

- Recover and complete the previously unpublished adversarial-audit repair set.
- Require evidence of write completion during reconciliation; record explicit
  operator attestations separately and preserve terminal states.
- Share LRO deadlines across retries/results and reject incomplete HTTP bodies.
- Validate plan intent, supported artifact roles, strict JSON, and direct targets.
- Recheck plan expiry after preflight and after authentication before dispatch.
- Add fail-closed journal validation; reject malformed pagination and direct
  artifact/field-contract inputs.
- Expand the suite to 273 offline tests and refresh README, operations and evidence.
- Keep GitHub Actions excluded and live/Desktop verification explicitly pending.


## 0.1.0rc2 — 2026-09-10

### Changed

- Removed GitHub Actions and Dependabot configuration; checks are explicit local commands.
- Added `scripts/verify_local.py` for repository policy, deterministic examples, tests,
  coverage, packaging, and opt-in quality/dependency checks with saved local evidence.
- Updated the pytest development pin to 9.0.3 to address CVE-2025-71176.
- Expanded private-file and credential-pattern checks, including an explicit tracked-file mode.
- Refreshed README, contributor guidance, compatibility notes, and verification evidence.

### Fixed

- Incomplete HTTP responses are classified as transport failures without exposing response content.
- Write-side HTTP 408 is treated conservatively as an unknown outcome, without automatic retry.
- Invalid or non-finite HTTP budgets are rejected before a request.
- Restore checks previously unresolved writes before sending a replacement definition.
- Reconciliation now uses the same workspace lock as deploy/restore.
- Added regression tests for these boundaries. Cloud/Desktop validation remains separate.

## 0.1.0rc1 — 2026-09-10

A review candidate replacing the original one-off scripts. Not a published package or verified cloud release.

### Added

- Import-safe Python package and command-line entry point.
- Enhanced PBIR source validation, field/type contracts, deterministic builds, and explicit schema-cache acquisition/validation.
- Explicit tenant/workspace/model/report targets; no production target selection.
- Online read-only plans, expiring confirmations, source/remote drift detection, and creation collision checks.
- Azure CLI documented token acquisition without reading private token-cache formats.
- Bounded read retries, safe pagination, long-running-operation handling, and conservative unknown-write outcomes.
- Private journals, pre-update report-definition backups, verification, reconciliation, and explicit restoration.
- Synthetic 120-row model and three-page/nine-visual PBIR example with a reproducible generator.
- Offline unit/API-contract/failure tests, CI definitions, packaging checks, operational documentation, and a gated owner-run live smoke script.

### Removed from the supported current tree

- Bundled third-party NVDA records without documented redistribution rights.
- Destructive push-data refresh and undocumented binary PBIX modification scripts.
- Duplicated long-form instructions containing environment-specific identifiers and unsupported claims.

### Migration and limits

This is a breaking redesign. Existing reports using PBIR-Legacy are not automatically migrated. Git history is not rewritten. Cloud and Desktop verification remain explicit release gates; see `docs/VERIFICATION.md`.
