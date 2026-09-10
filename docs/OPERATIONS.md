# Operations and recovery

## Before a deployment

Keep target configuration, plans, resolved definitions, schema caches, journals, and backups in private ignored directories. Obtain approval for the exact development/test workspace. Use a compatible existing model in that workspace. Complete full upstream-schema validation before planning online.

`plan --online` inspects the target but does not mutate it. It uses definition-retrieval POST requests where the API requires them. An offline plan is educational output and can never authorize a deployment.

A plan is valid for 30 minutes. Do not edit a plan to extend it; generate and review another plan. The checksum detects accidental modifications, not a malicious local actor who can recalculate it. Confirmation also checks exact source, contract, schema snapshot, target, and preflight report/field-contract fingerprints. It is repeated after preflight and immediately before dispatch, after authentication. The field-contract hash covers column names/types and measure names, not DAX expressions or model data.

## Updating an existing report

Set `report_id` in the private target file. The selected report must already be bound to the selected semantic model. A display name, when supplied, is an additional assertion, never a lookup key. Generate a new plan, review its exact report ID and diffs, then deploy without `--allow-create`.

A matching definition yields a no-op after rechecking remote state. The tool does not guarantee a no-op for arbitrary service-normalized definitions; unexplained differences are surfaced.

## State and outcomes

Each actual write has a run directory under `.fabric-report/runs/` containing `candidate.json`, `journal.json`, and—for an update—`backup.json`. The journal is written before the request. Files are private but not encrypted. Do not include them in public bug reports or CI artifacts.

| Status | Meaning | Operator response |
|---|---|---|
| `prepared` | Local candidate/backup prepared; write not yet entered | Check process state before any cleanup |
| `mutating` | Request may be in progress | Do not send another write |
| `verifying` | Write completion established; definition comparison pending | Finish reads or reconcile |
| `verified` | Canonical definition and model binding matched | Still perform visual/manual checks |
| `failed` | Explicit failure was established | Inspect safe error category and service logs; regenerate plan only after understanding the cause |
| `unknown` | Completion was not established | Preserve evidence and reconcile; the write might already have succeeded |
| `verification_failed` | Report could not be proven equal to the candidate | Inspect remote changes and consider explicit restore |
| `restored` | A later verified restore recovered this run's previous definition | Preserve linked evidence until reviewed |

An unresolved journal blocks new deployments to that workspace when they share the same state directory. A lock survives a process crash; check that no related process is running before manually removing a stale lock. Never delete the run journals to bypass uncertainty.

## Reconcile an uncertain operation

```bash
fabric-report reconcile --run .fabric-report/runs/RUN_DIRECTORY --expected-workspace YOUR_WORKSPACE_ID
```

Reconciliation takes the same workspace lock and issues no new report write. Only
unresolved journals can be reconciled; use `verify` for a completed run. A corrupt
journal blocks operation until the owner investigates it privately. Do not delete
or edit journals merely to bypass this guard.

A recorded operation ID is polled to completion. An explicitly failed operation is
persisted as `failed` and returns exit code 4. Failure does not prove there were no
partial effects; investigate the target before generating another deployment plan.

A handle recovered from matching service-side evidence can be supplied explicitly:

```bash
fabric-report reconcile --run .fabric-report/runs/RUN_DIRECTORY --expected-workspace YOUR_WORKSPACE_ID --operation-id VERIFIED_WRITE_OPERATION_ID
```

The handle must belong to this run; it cannot replace an already recorded handle.
For creation, the operation result identifies the report. Supply `--report-id` only
when that report identity has been independently established, not by a name match.

If the handle was lost and cannot be recovered, **first establish completion using
service-side logs/evidence**. Only then may an operator attest completion with the
exact run-directory UUID:

```bash
fabric-report reconcile --run .fabric-report/runs/RUN_UUID --expected-workspace YOUR_WORKSPACE_ID --report-id VERIFIED_CREATED_REPORT_ID --confirm-completed RUN_UUID
```

A matching snapshot without completion evidence is not sufficient. Attestation is
stored as `completion_basis: operator-attested`, never disguised as API proof.
An uninvestigated uncertain operation must remain blocked.

## Restore a previous report definition

Recovery is intentionally manual and exact. Use the backup taken before the problematic update. It restores the definition on the same report/model; it does not restore model data, refresh state, labels, permissions, or item metadata.

1. Review the backup's target and checksum and ensure the model remains available/compatible.
2. Use `inspect` to read the report's **current** fingerprint. Record what will be replaced.
3. Acquire a schema cache matching the backup's schema versions if necessary.
4. Confirm the backup hash, exact workspace, target, and expected-current hash.

```bash
fabric-report inspect --target .fabric-report/target.json
fabric-report schemas fetch --backup .fabric-report/runs/UPDATE_RUN/backup.json --out .schema-cache-restore
fabric-report restore --backup .fabric-report/runs/UPDATE_RUN/backup.json --target .fabric-report/target.json --schema-cache .schema-cache-restore --confirm REVIEWED_BACKUP_SHA256 --expected-workspace YOUR_WORKSPACE_ID --expected-current-hash REVIEWED_CURRENT_ARTIFACT_SHA256
```

Before restoring, the tool checks local unresolved-write journals in the same tenant/workspace. A recorded operation is polled to a terminal state. An uncertain write without an operation handle blocks restoration: establish the outcome through service-side evidence and reconciliation rather than deleting the journal. This protects against an older operation completing after the restore.

Restoration takes a new backup of the current definition before changing it and verifies the resulting definition. It refuses an unexpected current hash. Recovery can still fail because of tenant permissions, unsupported/encrypted-label definitions, model removal, concurrent writers, or network/service behavior. Do not describe this as whole-environment transactional rollback.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Command completed; read the JSON result for its exact scope |
| 1 | General/input/state error with sensitive details suppressed |
| 2 | Configuration, artifact, schema, or validation failure (also argparse usage errors) |
| 3 | Authentication failure |
| 4 | API failure with a known error response or explicit unsuccessful operation |
| 5 | Unknown write outcome or interruption; reconcile before retrying |
| 6 | Verification mismatch |
| 7 | Conflict, stale plan, existing output, or local lock |

## Cleanup and retention

The public CLI has no delete command. After a smoke test, the owner should inspect the exact newly created report ID and delete **only that test-owned report** in the disposable workspace. Do not delete a pre-existing model or report based on a name match. Preserve private evidence until the candidate has been reviewed, then apply an intentional retention policy.

## Timeout semantics

Polling, read retries within an operation, and result retrieval share a remaining
LRO deadline. A request cannot deliberately restart that budget or poll earlier
than Retry-After. The HTTP transport checks body length, size and elapsed time.
Blocking DNS/OS reads are not hard-preempted: this is not an operating-system
watchdog. Late responses are not treated as timely success.
