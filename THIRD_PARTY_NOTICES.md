# Third-party notices and asset provenance

## Project materials

The replacement Python implementation, documentation, synthetic generator, CSV, theme, and report/model example were authored for this project with AI assistance and are offered under the root MIT License. The maintainer should review and accept that license before merging. No third-party market observations, logos, screenshots, or binary Power BI samples are included in this candidate tree.

The example uses Microsoft's publicly documented PBIR, PBIP, TMSL, M, and DAX formats. It is source-generated, not falsely attributed to a Power BI Desktop export. Format compatibility must be checked independently.

## External dependencies

The core runtime uses only Python's standard library. Optional schema validation uses `jsonschema` (MIT) and `referencing` (MIT), with their dependency licenses retained by package installation. Development tools retain their own licenses. Dependency versions and vulnerabilities must be reviewed when updating the tool environment.

Microsoft's schemas are not copied into the distributed source archive. The `schemas fetch` command obtains them into a private local cache from Microsoft's schema namespace. They retain their upstream licensing and terms; the project MIT License does not purport to relicense them. Review the upstream [Microsoft JSON schemas repository](https://github.com/microsoft/json-schemas).

GitHub Actions are referenced by reviewed full commit SHA; their code and terms remain upstream. The dependency manifest is not a reproducible, hash-pinned lock for all transitive developer tooling. See `docs/COMPATIBILITY.md` for this limitation.

## Historical data

The original repository history may still contain `NVDA.csv` and older experiment documentation. The candidate's MIT License does not establish redistribution rights for historical third-party data. The owner must resolve provenance/history separately; see `docs/MIGRATION.md`.
