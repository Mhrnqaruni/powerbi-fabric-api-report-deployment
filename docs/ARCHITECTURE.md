# Architecture

## Components and boundaries

| Module | Responsibility | Must not do |
|---|---|---|
| `artifacts` | Load a bounded enhanced-PBIR tree; normalize JSON; validate identities, positions, paths; bind a copy; fingerprint/diff | Read tokens, modify source, decide cloud targets |
| `contract` | Validate explicit column/measure references and compare minimal model metadata extracted from TMSL | Fetch rows, evaluate DAX, claim universal model compatibility |
| `schemas` | Acquire a bounded Microsoft schema graph; validate from a hash-checked offline cache | Follow arbitrary hosts or retrieve schemas during validation |
| `auth` | Obtain a short-lived Fabric token via Azure CLI's supported command for the selected tenant | Scrape another tool's private cache or print token/error output |
| `http` | HTTPS, endpoint origin checks, read retries, pagination, operation tracking | Retry writes blindly or redirect bearer tokens |
| `engine` | Plan, guard, journal, back up, mutate, verify, reconcile, restore | Create models, refresh data, choose first same-name report, imply transactional rollback |
| `state` | Validate private journal identity, status, action, and checksums | Treat corrupt state as no outstanding write |
| `cli` | Parse explicit arguments, run the selected command, return safe JSON/errors | Authenticate when invoked with no command or during offline commands |

## Build and comparison

Canonical UTF-8 JSON uses sorted object keys, compact separators, finite numbers, and a final LF. Integer-valued floats are normalized to integers. Array order remains significant. Binary assets retain their bytes. Base64 encoding is a wire representation, not encryption.

A manifest records each part's path, byte count, and SHA-256. The artifact fingerprint hashes the manifest. During comparison, the `definition.pbir` connection string is normalized to its single semantic-model ID; other JSON fields are preserved. This accommodates expanded connection-string spelling without hiding unrelated service changes.

Source and resolved output are separate. `bind()` produces a new artifact; it never writes a tenant/model identifier into tracked source. `.platform` is not deployed, and `updateMetadata=true` is never requested.

## Planning and deployment

An online plan checks the exact workspace and model, requests TMSL metadata, validates the contract, and inspects an exact report or creation-name collision. It records the current report fingerprint and model field-contract fingerprint (column names/types and measure names, not expressions, relationships, or security). It expires after 30 minutes.

Apply validates the plan checksum and explicit confirmation, exact expected workspace, source/contract/schema fingerprints, action, and target. It reacquires remote state under a local workspace lock before writing. Changes between plan and apply cause a stop. Approval is rechecked after preflight and after token acquisition before dispatch. Identical updates are a no-op.

The lock protects processes sharing one private state directory. Preflight checks cannot prevent a competing actor changing the service after the last read. There is no claim of distributed locking, ETags, or atomic compare-and-swap.

## Journal lifecycle

`prepared → mutating → verifying → verified`

Known API failures record `failed`. An uncertain write/interrupt records `unknown`. A completed write whose definition cannot be verified records `verification_failed`. Unresolved journals block later deployments to the workspace until reconciled or recovered. Successful restore marks its source run `restored`.

A pre-update backup is committed locally before the write. It contains the prior definition, exact target, minimal model contract, and fingerprints. It can contain private values in report filters/bookmarks and must not be public. Backups are integrity-checked, not encrypted or digitally signed.

## Scope decisions

Read [ADR 0001](adr/0001-scope-and-tradeoffs.md). The key tradeoff is a small, testable report-deployment boundary rather than an incomplete all-purpose BI platform. The semantic model is provisioned separately. Model definitions are inspected in memory; complete TMSL expressions are not written into deployment journals.
