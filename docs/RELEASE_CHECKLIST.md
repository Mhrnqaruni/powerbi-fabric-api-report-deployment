# Release and portfolio checklist

Use this as an evidence checklist, not a promise that every item is already complete.

## Code candidate

- [ ] Review the exact candidate SHA and its complete replacement diff.
- [ ] Pass offline tests, generator check, repository policy, and wheel installation smoke test.
- [ ] Record local test results and the OS/Python versions actually exercised; do not imply untested platform coverage.
- [ ] Pass full official-schema validation; retain the schema manifest and its SHA.
- [ ] Review the resolved dependency inventory and vulnerability audit; no ignored high/critical finding.
- [ ] Review source, packaging contents, local verification scripts, data rights, and licenses.
- [ ] Run a dedicated history-aware secret scan and resolve findings; lightweight checks are not certification.

## Authorized live evidence

- [ ] Record Desktop version; open/refresh synthetic PBIP/model successfully.
- [ ] Record candidate SHA, source/model fingerprints, schema manifest, OS/Python/CLI versions.
- [ ] Use an allowlisted disposable workspace; approve the exact plan.
- [ ] Create, verify, update, verify, repeat to a no-op, and restore successfully.
- [ ] Verify the three pages/nine visuals, date coverage, and expected KPI values.
- [ ] Capture sanitized screenshots/recording without tokens, account identifiers, or private metadata.
- [ ] Confirm cleanup of only test-owned resources; preserve private evidence until reviewed.

## Owner publication decisions

- [ ] Resolve historical CSV provenance and decide whether old history can remain public.
- [ ] Accept code/asset license and author metadata.
- [ ] Protect the default branch and require review; enable available reporting/push protection.
- [ ] Review/merge the PR separately; do not force-update the original history accidentally.
- [ ] Publish a tag/release only for the reviewed SHA, with checksums and honest compatibility notes.
- [ ] Change evidence labels only for checks actually executed.

## CV wording

After the live walkthrough succeeds, an accurate project description is:

> Built a Python CLI to validate and deploy version-controlled Power BI reports, with explicit deployment plans, target/model checks, deterministic artifacts, automated failure-path tests, and verified report-definition recovery in a disposable Fabric workspace.

Before live validation, describe it as a **tested deployment-tool release candidate/prototype**, not as proven production delivery. Do not claim full CI/CD, real-world performance gains, zero downtime, universal CSV support, or production readiness without evidence. Be prepared to explain the design and limitations independently of AI assistance.
