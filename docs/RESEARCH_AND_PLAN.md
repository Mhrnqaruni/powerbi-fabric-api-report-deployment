# Research, redesign plan, and requirement map

## Basis and corrections

The starting point was the original repository at `e04d3d4de627fe258121d3fcaa792c220c4e4b93`, the owner's supplied remediation plan (which ends at the beginning of P1.1), and the official API sources below. The supplied plan's safety and reproducibility direction is retained. Its "no POST during plan" criterion is corrected: Fabric definition reads use POST without mutating the item.

The redesign removes data replacement from the core instead of trying to make a two-API data/report change transactional. It also makes model-contract checks and post-deployment rendering evidence distinct gates, rather than treating successful JSON validation as proof of a working report.

## Official-source register

| Assumption | Primary source | Consequence |
|---|---|---|
| PBIR versus PBIR-Legacy | [Report definition](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/report-definition) | Accept enhanced definition hierarchy; reject legacy root layout |
| Create/update report contracts | [Create](https://learn.microsoft.com/en-us/rest/api/fabric/report/items/create-report), [update](https://learn.microsoft.com/en-us/rest/api/fabric/report/items/update-report-definition) | Explicit create/update endpoints; no `.platform` metadata mutation |
| Definition retrieval | [Report getDefinition](https://learn.microsoft.com/en-us/rest/api/fabric/report/items/get-report-definition) | Non-mutating POST is permitted for plans/backups; labels are outside recovery scope |
| Model metadata format | [Model getDefinition](https://learn.microsoft.com/en-us/rest/api/fabric/semanticmodel/items/get-semantic-model-definition), [model definition](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/semantic-model-definition) | Request TMSL and inspect `model.bim` table/column/measure metadata |
| Asynchronous operations | [Fabric LRO](https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation) | Honor operation headers/waits; distinguish operations with and without results |
| Authentication | [Azure CLI account](https://learn.microsoft.com/en-us/cli/azure/account#az-account-get-access-token), [identity support](https://learn.microsoft.com/en-us/rest/api/fabric/articles/identity-support) | Explicit tenant/audience, supported command contract, no private-cache scraping |
| Source format and privacy | [Power BI report project](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report), [PBIP](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-overview) | Public schemas; preview caveats; metadata may contain private filter values |
| Push-model direction | [Real-time streaming](https://learn.microsoft.com/en-us/power-bi/connect-data/service-real-time-streaming) | New push/streaming model creation cutoff after 2027-10-31; not the core architecture |

Reviewed 2026-09-10. These references describe platform contracts; they do not attest that this particular candidate was deployed successfully.

## Implemented sequence

1. **Contain and narrow:** remove the unverified third-party CSV and unsafe/duplicated experiment implementation from the candidate tree; retain history decisions separately.
2. **Separate package responsibilities:** artifacts, model contracts, auth, transport, orchestration, and CLI are independently importable/testable.
3. **Add safety boundaries:** explicit targets, production refusal, plan checksums/expiry, guarded creation, preflight drift, private backup/journal, known versus unknown outcomes.
4. **Build a reproducible example:** 120 synthetic rows, self-contained model, enhanced PBIR with stable page/visual identities, exact generated-file checks.
5. **Verify locally:** network-blocked unit/contract/failure tests, coverage, repository policy, wheel build/install, and offline fresh-install commands.
6. **Provide local checks:** one explicit local runner for tests, coverage, source/package policy, optional lint/type checking, and an opt-in online dependency audit. No Actions workflow is shipped.
7. **Prepare owner-run gates:** Desktop/load/publish, disposable-workspace lifecycle, visual checks, sanitized evidence, history/license/account-settings decisions, and release approval.

## Requirement map

| Original need | Candidate implementation | Remaining proof |
|---|---|---|
| PBIR accuracy | `artifacts`, public-schema cache, enhanced example | Retained official-schema evidence + Desktop/service walkthrough |
| Data rights | Original synthetic generator/data/model; no NVDA CSV in new tree | Owner decision on historical data/license |
| Supported auth | Azure CLI command adapter; tenant/expiry checks | Authorized live login and permissions |
| Mutation safety | `engine` plan/deploy/restore/reconcile; `http` no blind write retry | Real disposable lifecycle and operator review |
| Determinism | Canonical parts, fixed example identities, generator check | Recorded tests on supported environments |
| Local verification | Network-blocked tests, safety cases, package and repository checks | Exact candidate local results; optional online audit |
| Public documentation | README, support matrix, threat model, operations, data, migration | Owner review and actual screenshots/demo |
| Portfolio evidence | Honest capability wording and release checklist | Demonstrated cloud/visual results, no invented metrics |

## What was deliberately not built

No universal CSV mapper, data replacement engine, production switch, custom visual ecosystem, broad identity abstraction, automatic merge/release, history rewrite, or claim of end-to-end CI/CD. These are separate projects or later requirements, not missing checkboxes to camouflage with placeholder implementations.
