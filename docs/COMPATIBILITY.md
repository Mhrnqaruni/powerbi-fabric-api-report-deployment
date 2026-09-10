# Compatibility and support boundary

API assumptions rechecked on **2026-09-11**. This is an intentionally narrow 0.1.0rc3 candidate.

| Area | Candidate support | Evidence required / exclusions |
|---|---|---|
| Python | 3.11, 3.12, 3.13 target matrix | Local runtime and prior multi-platform evidence are recorded in VERIFICATION.md |
| OS | Portable standard-library implementation; no hosted workflow required | Real Azure CLI invocation and filesystem permissions require platform checks |
| Report format | Enhanced PBIR, `definition/` tree plus `definition.pbir` | Root `report.json` PBIR-Legacy rejected; schema version support is validated against an acquired cache |
| Visuals | Explicitly bound built-in line/clustered-column/bar/area/card/table visuals | Custom visuals, hierarchy/variation bindings, visual calculations, bookmarks, mobile files, and unknown definition roles are refused |
| Model | Existing model in the same workspace; TMSL model-definition access; explicit typed columns/measures | No push-model creation, data ingestion, model deployment, DAX evaluation, or implicit rebinding |
| Deployment | Create or update explicit report definition in development/test | Environment labels are assertions, not production detection; no metadata/label edits or automatic deletion |
| Identity | Azure CLI documented token command for an explicit tenant | Actual user/SP/managed-identity paths must be verified separately; no claim of universal tenant support |
| Recovery | Same-report definition restore on the same available model | No restore of rows, refresh state, model content, labels, access grants, or service-side unrelated settings |
| Concurrency | Local workspace lock + preflight drift fingerprints | No cross-machine lock or server-side atomic precondition |
| Verification | Canonical definition and model-binding comparison | Not rendered-data correctness or a screenshots/visual test |

## Dependencies and packaging

The installable core declares no third-party runtime dependencies. Build tooling is `setuptools==82.0.1`. Optional schema validation pins direct dependencies (`jsonschema==4.26.0`, `referencing==0.37.0`); developer extras pin the intended test tool versions. The installed review environment differs as documented in VERIFICATION.md.

These pins **do not constitute a complete, hash-locked transitive development environment**. The local runner records installed tool versions. Run its optional vulnerability audit in a fresh virtual environment; no hosted workflow or automatic dependency update is included. Upgrading a schema/tool snapshot is a reviewed dependency change. No external schema is silently retrieved during validation.

## PBIR status and Desktop

Microsoft's project/PBIR documentation includes preview considerations and evolves. The example's report schema is 3.1.0, page/visual schemas are 2.0.0, and definitionProperties is 2.0.0 with binding version 4.0. The model uses TMSL compatibility level 1702. A compatible Desktop installation is needed to open/publish the self-contained example.

The generated PBIP, model refresh, DAX results, and service rendering have not been established merely by generating the files. Record an actual successful walkthrough and exact Desktop version before claiming support. New upstream schema versions, service normalization, tenant policy changes, and API behavior can require updates even when the REST URL remains `/v1`.

## Alternatives

Use [Fabric CLI](https://learn.microsoft.com/en-us/rest/api/fabric/articles/fabric-command-line-interface) for broader interactive item management, or Microsoft's [fabric-cicd](https://github.com/microsoft/fabric-cicd) for supported repository-wide deployment scenarios. This project is a focused, transparent deployment-control example, not a claim to supersede either product.
