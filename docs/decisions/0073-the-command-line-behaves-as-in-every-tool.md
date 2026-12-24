# ADR-073: The command line behaves as in every tool of the ecosystem

**Date:** 2026-12-24
**Status:** Accepted
**Amends:** [ADR-053](0053-message-catalog-and-english-machine-output.md) (amendment 2: Polish with its letters in the terminal), [ADR-052](0052-command-catalog-for-machines-and-tool-families.md) (decision 10: `kartograf mcp`), [ADR-072](0072-old-names-live-for-one-minor-release.md) (decision 3: a repeated flag is an error)
**Standard:** Nogat 1.13: AGI §3, DEV-12.2, DEV-18.6

**Context:** After the names ([ADR-072](0072-old-names-live-for-one-minor-release.md)) the behaviour still differed from the
convention: `--json` worked only after the command, a repeated flag dropped its first value, a mistake of the line had one
reason, `usage`, for all, a missing file was a wrong value or, for a GeoPackage, an empty file that the read itself made,
progress went to stdout, `--check` wrote a file and `cache clear` asked nothing.

**Options considered:**
- (a) Another parser library. It would replace the parser that the catalog builds and every test of its help, for what a few
  argparse actions do - rejected.
- (b) `--details` of `elevation availability` as an option of `check_availability` too, so that the CLI and the library agree.
  The document always has the details, so the option would do nothing there - rejected.
- (c) argparse as it is, with actions of its own; what a person wants to read more of is `--verbose` (chosen).

**Decision:**
1. **General flags.** `--json`, `--lang`, `--verbose`, `--quiet`, `--version` and `--help` are on the program, on every group
   and on every command. A flag before the command is moved behind it before the line is parsed.
2. **One value once.** A flag of one value given twice is `repeated_option`; a list adds its values. A switch has `--x` and
   `--no-x`, and the last one counts; `--check`, `--force`, `--yes` and the general flags have no opposite.
3. **A mistake names itself.** `details.reason` is `unknown_command`, `unknown_option`, `missing_option`, `repeated_option`,
   `wrong_type`, `out_of_range`, `not_allowed` or `exclusive_options`, and `details.flag` the flag as typed. The library gives
   the same reasons for an option of a call. A file given to a call that does not exist is `not_found` (exit code 3,
   `path_missing`); a GeoPackage is opened for reading only.
4. **stdout is the result.** `--json` is one line. Progress is a line `[3/12] <unit>` on stderr. `--check` writes nothing: a
   plan is kept by `--check --json > plan.json`, and `--plan` reads that envelope or the plan alone.
5. **The log has a level.** `log_level` of the settings (`KARTOGRAF_LOG_LEVEL`, `NOGAT_LOG_LEVEL`), `warning` by default;
   `--verbose` is `debug`, `--quiet` is `error`. `elevation availability --verbose` also lists the sheets of each combination,
   which `--details` did.
6. **`cache clear` is agreed to:** a question at a terminal, `--yes` elsewhere. `--check` says what the cache holds.
7. **Polish has its letters in the terminal.** Both streams are UTF-8, so nothing is folded.
8. **`kartograf mcp`** starts the server of `kartograf-mcp`; the script stays for the clients configured with it.
9. **For the time of the old names** the sheet code of `sheet parse` without `--sheet`, `--details` and a plan file of
   `--check --plan` still work, with `deprecated`, and `config show --json` has `keys` beside `settings`.

**Consequences:**
- A positional parameter does not exist in the declarations any more.
- A program that reads the text output finds Polish letters where it had ASCII. The text is no interface; `--json` is.
- A caller that repeated a flag to replace its value gets an error.
