# Migration from the original experiment

## This is a breaking redesign

The new CLI deploys enhanced PBIR against an existing semantic model. It does not run the old scripts, clear model rows, convert PBIX internals, or automatically migrate existing PBIR-Legacy reports. Convert/prepare reports using a supported Power BI workflow and validate the resulting artifacts separately.

The new current tree should not contain these original paths:

```text
NVDA.csv
PowerBI-CLI.md
Correct-PowerBI-CLI.md
new-approach/config.py
new-approach/push_data.py
new-approach/deploy_report.py
new-approach/report/.platform
new-approach/report/definition.pbir
new-approach/report/report.json
old-approach/create_report.py
old-approach/push_to_powerbi.js
```

A new README and `.gitignore` replace their original versions. The old directories contain only migration notices. The branch diff should make all removals visible; copying a ZIP on top of a checkout without removing obsolete tracked files is not a complete migration.

## Preferred path: review branch and pull request

Review `integration/public-readiness-20260910` against `master`. Keep the default branch unchanged until code review, recorded local checks, data/license review, and live gates are resolved. No history rewrite, force push, merge, visibility change, or release is part of this candidate.

## ZIP fallback

Extract the archive into a separate directory. Run the offline quick start and tests there first. In the existing repository:

```bash
git status --short
git fetch origin
git rev-parse origin/master
# Expected reviewed base: e04d3d4de627fe258121d3fcaa792c220c4e4b93
# Stop if there is unrelated local work or the remote base has changed.
git bundle create ../powerbi-before-redesign.bundle --all
git bundle verify ../powerbi-before-redesign.bundle
git switch -c review/public-readiness-zip origin/master
```

Keep the bundle private and outside the repository. Remove only the obsolete tracked paths listed above, copy the candidate files into the working tree without copying any `.git` directory, and inspect `git diff --stat` and `git status --short`. Do not use `git clean`, `reset --hard`, or force push as a shortcut. Use a new branch name if it already exists.

After tests and review:

```bash
git add README.md .gitignore .gitattributes .editorconfig pyproject.toml LICENSE CHANGELOG.md CONTRIBUTING.md SECURITY.md THIRD_PARTY_NOTICES.md src tests scripts examples docs .github old-approach new-approach
git add -u
git diff --cached --stat
# Review the complete staged diff before committing.
git commit -m "Rebuild as a plan-first enhanced PBIR deployment CLI"
git push -u origin review/public-readiness-zip
```

Then open a pull request, not an automatic merge.

## History, privacy, and data rights are separate

Removing a CSV or resource identifier in a branch does **not** remove it from the original commit, existing branches, forks, downloads, or caches. Decide whether the historical market data is redistributable and whether account/resource metadata is approved public information. IDs are not automatically credentials.

If actual credentials are discovered, revoke them independently of any Git cleanup. Only the owner should authorize a history rewrite or a sanitized successor repository. Consult [GitHub's sensitive-data removal guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository). Do not mix all-ref rewriting into the code PR.

## GitHub settings requiring owner action

Protect the default branch, require reviewed PRs and passing checks, enable available secret scanning/push protection and private vulnerability reporting, and review repository access. Update the repository description to match the new scope; suggested text:

> Plan-first Python CLI for enhanced PBIR report deployment through Microsoft Fabric APIs, with explicit targets, reproducible artifacts, and tested definition recovery. Release candidate; live validation documented separately.

These settings cannot be established by adding files alone. A local-check script also does not prove that its checks passed.
