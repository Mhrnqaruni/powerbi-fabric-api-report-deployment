# Security and failure model

## Assets and trust boundaries

Protect bearer tokens, deployment targets, report metadata (which can contain filter values), semantic-model definitions, private backups/journals, and the integrity of source artifacts/plans. The public source repository, a local administrator, tenant administrators, and arbitrary other deployment tools are separate trust boundaries.

The tool assumes a trusted, private, user-owned working directory and a reviewed schema snapshot. It does not protect against a malicious local administrator who can edit code, plans, and checksums together. Checksums detect accidental drift relative to their recorded values; they are not signatures or access control.

## Implemented safeguards

| Risk | Control | Residual limit |
|---|---|---|
| Wrong tenant/item | Explicit tenant, UUID validation, exact resource identity/type checks, expected workspace, report-ID updates | A user can still intentionally configure the wrong but accessible test workspace |
| Accidental creation/update | Reviewed plan, expiry rechecked before dispatch, exact checksum confirmation, explicit create flag | Confirmation is not a substitute for reading the plan |
| Token exfiltration | Fixed Fabric HTTPS origin; no redirects; safe operation/pagination URLs; no raw response/token logs | Trusted Azure CLI, TLS trust store, local machine, and proxy environment still matter |
| Path traversal / oversized artifacts | Safe relative paths, symlink rejection, supported-role allowlist, case-collision checks, per-file/total/part limits | Filesystem races by a malicious local actor are outside the support model |
| Untrusted schemas | Explicit unauthenticated fetch to Microsoft namespace; bounded graph; offline cached validation; hashes | Cache provenance and a compromised upstream publisher require human review |
| Lost response after write | No automatic write retries; journal before mutation; operation/result reconciliation | Some create outcomes require owner investigation when no ID was received |
| Partial/inconsistent change | Definition backup before update, post-write comparison, manual restore | Not an atomic transaction; external writers can race the preflight |
| Sensitive public evidence | Synthetic fixtures, ignored runtime directories, suppressed raw responses | Owners must inspect filters/bookmarks, images, logs, history, and previous CI artifacts |

## Limits and default budgets

Per report part: 8 MiB. Total decoded report: 64 MiB. Maximum parts: 2,000. Schema graph: 128 documents/32 MiB. HTTP socket timeout: 30 seconds. Read attempts: four. Maximum individual server wait: 120 seconds. LRO budget: 900 seconds, with an additional iteration bound. Plans expire after 1,800 seconds.

These are project limits, not statements of Microsoft's service quotas. A wait outside the configured budget aborts rather than violating `Retry-After`. A running server operation can outlive the client; reconcile it. The response-reading deadline is checked between bounded reads, not a hard real-time cancellation guarantee for a blocked operating-system call.

## Private state

Malformed journals fail closed. A matching report snapshot does not prove that an earlier write is terminal. Where no operation handle can be recovered, only an explicit operator attestation after service-side investigation can establish the documented recovery basis; it is recorded as attestation, not API proof.

`.fabric-report/` contains targets, plans, resolved artifacts, operation IDs, previous report definitions, and model metadata. POSIX files are created with restrictive modes; Windows users must use a private directory and appropriate ACLs. Backups are not encrypted by the package. Prefer an encrypted user-owned disk and a deliberate retention policy.

Do not upload this directory in public CI. A source-controlled test fixture is not permission to publish equivalent tenant data. The minimal backup contract includes names/types, not complete M/DAX expressions, but even names can be private.

## Non-goals

No credential revocation, Azure tenancy provisioning, encrypted backup service, distributed locking, rollback of data rows/permissions/labels, formal security certification, or guarantee of zero downtime. Full history scanning and account-level controls are owner release tasks. A lightweight repository check is not a substitute for a dedicated secret scanner.
