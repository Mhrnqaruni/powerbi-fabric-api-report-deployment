# Authorized disposable-workspace validation

**This document is a procedure, not evidence that a cloud run has occurred.** Nothing here runs on ordinary pushes or pull requests. Do not execute it against production.

## 1. Establish the candidate and environment

Use a clean checkout of the exact reviewed candidate. Record `git rev-parse HEAD`, `git status --short`, Python/OS/Azure CLI versions, and Power BI Desktop version. Confirm no unrelated edits. Install the package/schema extra in an isolated environment.

The owner must authorize one disposable workspace and confirm the selected identity has workspace/report/model access. Licenses, capacity, encrypted sensitivity labels, and tenant policy can affect available APIs. This project does not provision or infer them.

## 2. Validate and publish the example model

Run offline validation and the generator check. Open `examples/Synthetic.pbip` in Power BI Desktop with the relevant project/format features enabled. This candidate is source-generated; record actual Desktop acceptance rather than assuming it. Refresh the embedded synthetic table and verify its 120 rows, numeric types, first null return, and measures.

Publish the example model/report to the disposable workspace using the normal supported Desktop workflow. Record the model ID privately. The smoke test creates a **different, uniquely named report** against that model; it never deletes the model or the Desktop-published report.

Prepare `.fabric-report/target.json` from `examples/target.example.json`: use your explicit tenant/workspace/model IDs, `environment: "test"`, and `report_id: null`. Sign in with `az login --tenant YOUR_TENANT_ID --allow-no-subscriptions`.

## 3. Acquire and validate schemas

```bash
fabric-report schemas fetch --source examples/Synthetic.Report --out .schema-cache
fabric-report validate --source examples/Synthetic.Report --contract examples/model-contract.json --schema-cache .schema-cache
```

Keep the manifest and its SHA as the exact schema dependency snapshot. Never ignore a schema failure just to proceed to deployment. Schema success does not prove Desktop or service rendering.

## 4. Execute the explicitly approved API lifecycle

The following opt-in script creates a new report, updates one page title, verifies a repeated update is a no-op, restores the prior definition, and verifies the restored result. It records private plans/journals/evidence. It does not delete resources, provision identities, or verify rendered visuals.

```bash
python scripts/live_smoke.py --target .fabric-report/target.json --schema-cache .schema-cache --expected-workspace YOUR_DISPOSABLE_WORKSPACE_ID --candidate-sha EXACT_REVIEWED_COMMIT_SHA --execute-disposable-lifecycle
```

The SHA is recorded as supplied by the operator; verify it corresponds to the clean checkout. The script refuses an existing report ID, missing approval flag, production target, or mismatched expected workspace. Stop after an uncertain outcome and use the operational recovery procedure instead of rerunning.

## 5. Verify the rendered report manually

Open the newly created report by its exact recorded ID. Check all three pages and nine visuals, titles, units, date coverage, and absence of blank/error visuals. Compare highest/lowest closing-price cards (118.04 / 98.02), volume total where inspected (70,301,073), and the first null return against the fixture. Inspect keyboard navigation, title readability, color contrast, and alt text; do not infer accessibility compliance from the presence of alt-text properties.

Repeat inspection after the update and after restoration. A report-definition API success is insufficient for this step.

## 6. Record evidence and clean up

Keep full run evidence privately. Publish only a sanitized summary: candidate SHA, tool/Desktop versions, schema manifest SHA, lifecycle stage results, visual-check result, and redacted screenshots/recording. Do not publish tenant/account identifiers, token output, raw API responses, private filters/bookmarks, or run directories.

After review, delete only the newly created `frd-smoke-...` report by its verified ID. Confirm whether the separately published model/report should be retained or removed; they are not automatically owned by the smoke script. Record the cleanup result privately.

## Failure is useful evidence

When Desktop, schema validation, model access, service normalization, or rendering fails, record the failing stage honestly, add a sanitized regression test where possible, and keep the release as a candidate. Do not change the README to claim a successful deployment that was not observed.
