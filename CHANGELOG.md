# Changelog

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
