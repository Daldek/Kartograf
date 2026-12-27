# ADR-072: Old names of commands and options live for one minor release

**Date:** 2026-12-24
**Status:** Accepted; the time of its names has ended, and [ADR-074](0074-new-sidecars-have-the-names-of-the-data-model.md) amends decision 6
**Amends:** [ADR-062](0062-camels-pl-catchments-and-gauging-stations.md) (`--version` of `hydro download`), [ADR-032](../DECISIONS.md#adr-032-choosing-the-data-year-year-range-stopping-on-conflict) (`--min-year` and `--max-year`)
**Standard:** Nogat 1.12: AGI §3 (AGI-3.4, 3.9, 3.10, 3.13 to 3.16, 3.20), DEV-8.2

**Context:** The standard gives one name to one thing in every tool. Kartograf had others: `store entries`, `--bbox-crs`,
`--min-density`, `--min-year` with `--max-year`, `--version` of a release, `--path` of a data file, the option `update` with
two values where the CLI had two flags, and five short flags. Scripts, stored calls and the programs that run Kartograf use
them, so a rename needs a time in which both work.

**Options considered:**
- (a) Old names as further parameters of the declarations. Every reader of the catalog (help, schemas, forms, MCP) would
  have to leave them out again - rejected.
- (b) A hard change, as for `download` in 0.8.0. A stored call would stop at the upgrade - rejected.
- (c) One table of old names, applied where a call comes in, before anything reads it (chosen).

**Decision:**
1. **One table, `kartograf.renames`.** The CLI and `parse_command` rewrite a line before it is parsed; `run_command`,
   `check_command`, `validate_command`, `format_command`, the MCP server and `kartograf server` read the options of a call
   through it; the library functions of the commands take the old keywords. Behind that point only the new names exist. An old
   name goes away by deleting its entry.
2. **A warning in every place.** The notice `deprecated` names the old name, the new one and the release that removes it: in
   `notices` of the envelope, on stderr of a run in text and before the error of a failed one, and in `--help` of the command.
   A Python keyword warns with `DeprecationWarning`. Lists, schemas and written lines have the new names alone.
3. **An old name beside its new one** is `validation_error` (`exclusive_options`); on a line it is the new flag given
   twice (`repeated_option`).
4. **`years` is one range.** The indexes are asked for a range, so `2018`, `2018-2022`, `2018-`, `-2022` and a list without a
   gap are accepted, and a list that leaves a year out is refused. `year` stays: it is a year of an edition in other groups.
5. **`crs` is written always.** `--bbox` without `--crs` still means EPSG:2180, with the same warning, and a line
   that Kartograf writes names it.
6. **Stored data keep their names.** `bbox_crs`, `min_year`, `max_year`, `min_density` and `version` in the `request` of a
   sidecar are the format `kartograf-meta/1`, not options; `command_for_file` gives the options of today.

**Consequences:**
- The functions of one track (`DownloadManager`, `download_laz_area`, `download_pl_cutout`, ...) keep `update`, `min_year`,
  `max_year` and `min_density`: they are no commands.
- The module `kartograf.renames` and its tests are deleted with the release it names.
