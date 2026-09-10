# ADR 0001: A narrow report-deployment boundary

- Date: 2026-09-10
- Status: accepted for the review candidate; live compatibility pending

## Context

The original experiment combined CSV aggregation, push-model creation, destructive row replacement, and hand-authored PBIR-Legacy layout deployment. Its useful idea was report delivery from code; combining independent mutation systems made safety and recovery ambiguous.

## Decisions

**Separate model provisioning/data loading from report deployment.** The CLI consumes an existing model ID and checks its metadata. It never clears table rows or replaces model contents. Microsoft documents a creation cutoff for new push/streaming models after October 31, 2027, so new push-model creation is not the long-term core.

**Accept enhanced PBIR only.** Keep a source-generated synthetic example using public schemas, but do not claim Desktop export or rendering evidence until observed. Reject unsupported visuals/references rather than guessing.

**Use explicit target identity and plans.** Update by report ID, not display name. Permit creation only with explicit approval and a collision check. Reject production in this first release. A local plan is an integrity/accident-prevention mechanism, not a cryptographic authorization system against a malicious local user.

**Use a small standard-library HTTP boundary.** Avoid a heavy SDK for a few endpoints. This reduces runtime supply-chain surface but increases responsibility for tests, transport limits, and keeping API assumptions current. Existing Fabric CLI/fabric-cicd tools remain better choices for broader deployment estates.

**Use documented Azure CLI token acquisition.** This gives an understandable initial local path and supports a preauthenticated CLI in future CI. It does not establish every identity mode as tested. No arbitrary environment credential fallback is attempted.

**Retry reads, not writes.** A timeout or server failure can follow an accepted write. Preserve evidence and reconcile rather than automatically duplicating operations. Honor server wait instructions within bounded budgets.

**Back up definitions, not an entire environment.** Restore the report definition on the same model, preserve item metadata, and state explicitly that rows, labels, permissions, model expressions, and data refresh are outside the backup scope.

## Consequences

The first release is intentionally conservative. Some otherwise valid Power BI projects are rejected; users need model-definition access; a real Desktop/cloud walkthrough remains required; service normalization can fail strict verification; external concurrency is still possible. These costs are preferable to undocumented unsafe behavior.

## References

See the dated official-source register in [RESEARCH_AND_PLAN.md](../RESEARCH_AND_PLAN.md).
