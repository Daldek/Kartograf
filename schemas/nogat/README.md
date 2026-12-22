# Copies of the Nogat standard

Verbatim copies (ERR-3, AGI-4.1) of the files below, from the
[Nogat](https://github.com/Daldek/Nogat) repository at the tag or commit named with each:

- `error_registry.json` (Nogat `standards/error_registry.json`, tag `std-1.5`, commit
  `1fc158e`; `standard_version` 1.5): error codes, exit codes and HTTP statuses.
  `src/kartograf/_errors.py` is generated from it with `uv run scripts/generate_errors.py`.
- `result-1.schema.json`, `error-1.schema.json` (Nogat `schemas/agent/`, tag `std-1.5`):
  the schemas of the result envelope and the error document.
- `commands-1.schema.json`, `command-list-1.schema.json` (Nogat `schemas/agent/`, tag
  `std-1.5`): the schemas of the command catalog and of its list, with the fields of a
  command form and the route `rest` (ADR-063).
- `server-1.schema.json` (Nogat `schemas/exchange/`, commit `0eb8fef`, standard 1.10, whose
  description no longer refers to plans): `nogat-server/1`, what a server answers at
  `GET /api/v1/server` (ADR-063).
- `scripts/nogat_interface.py` (Nogat `standards/reference/nogat_interface.py`, commit
  `91251e6` of Nogat's stage-3 plan branch): the readers and the writer of `interface/`
  (AGI-4.5) that `scripts/generate_interface.py` uses.

Standard 1.9 (Nogat `v0.9.0`) differs from these copies only in the registry's
`standard_version` and in the optional `computation_version` of the computation tools
(CMP-2.9) in `result-1`, `commands-1` and `command-list-1`; `error-1` is unchanged.

`tests/contract/` validates Kartograf's documents against them. Do not edit these
files; copy them again from a tag `std-<version>` when the standard changes.
