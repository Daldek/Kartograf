# Kartograf: instructions for Claude Code

Kartograf downloads official spatial data of Poland (GUGiK) and Czechia (CUZK), with Copernicus CORINE, ISRIC SoilGrids, EMODnet's bathymetry and coastline of the European seas and the state territories of Estonia, Finland, Lithuania, Latvia and Slovakia from their national registers (NMT/NMPT, orthophoto, LAZ, BDOT10k, SoilGrids, HSG, the sea DTM and more), and saves every file as a version in a store with a metadata sidecar. One command catalog drives the CLI `kartograf`, the Python library and the MCP server `kartograf-mcp`.

Profile: `tool` (DEV §1). What it is for: [README.md](README.md); scope: [docs/SCOPE.md](docs/SCOPE.md). Requirements are cited by ID (DEV, DOC, AGI, ERR, REL, ECO) from the [Nogat standard](https://github.com/Daldek/Nogat/tree/main/standards) (1.9 with Nogat `v0.9.0`; the copies of its registry and schemas and their commits: [schemas/nogat/README.md](schemas/nogat/README.md)); this repository holds no copy of the text (DEV-1.3).

## Critical rules

- **`v0.12.0` (2026-12-11) is released.** `v0.8.0` (2026-11-16) is a member of the first joint release of the ecosystem (Nogat release set `candidate-6`); `v0.8.1`, `v0.8.2` (2026-11-18), `v0.9.0` (2026-11-25), with the catchments and gauging stations of CAMELS-PL (ADR-062), `v0.10.0` (2026-12-01), a member of Nogat `v0.7.0` with the GUI, plans and scripts (ADR-063: `script generate`, `kartograf server`, `kartograf gui serve`) and the provider lines G, SG and Z (ADR-064), `v0.10.1` (2026-12-03), a patch of Nogat `v0.7.1` with the regulamin at `terms.html` and the start page's Open Graph tags (ADR-063 errata 3 and 4), `v0.11.0` (2026-12-07), with the footprints of unit files as the boundaries of their units for Archiwista's map (ADR-065, a breaking change of the `file_footprint` cache), and `v0.12.0`, the member of Nogat `v0.8.0` with the group `sea` of EMODnet (ADR-067) and the state territories of Estonia, Finland, Lithuania, Latvia and Slovakia (ADR-066), followed. The version of `develop` is still `0.12.0`, and opening the next `.dev0` is a release step (REL-1.1).
- Nogat `v0.9.0` (2026-12-13, release set `v0.9.0`, standard 1.9) takes `v0.12.0` unchanged as its member.
- Python only from the project environment: `uv sync --locked --all-extras`, then `uv run ...` or `.venv/bin/python` (DEV-6.2, DEV-6.3).
- `scripts/gate.sh` (ruff format, ruff check, mypy, offline tests with coverage, commit checks; also works from a worktree) is green before every commit (DEV-7.6). Tests are offline (`-m "not live"`, no network: `tests/conftest.py` fails a test that opens a socket); `live` tests only on purpose (DEV-10.1 to DEV-10.3).
- Downloaded data goes outside the repository and outside `/tmp`, always with an explicit `--root`. The metadata cache is in the user cache directory (`<cache_dir>/kartograf/metadata.db`), never in the current directory; `kartograf config show` reports every setting. If the data directory is unavailable, stop and ask. Tests write only in `tmp_path`.
- Git (DEV-3, DEV-4): work on `develop` or a topic branch `<type>/<topic>` from it; English Conventional Commits, author `Daldek <git@debever.pl>`, no `Co-Authored-By` trailer or other AI attribution. Without the maintainer's explicit approval: no merge into `develop` or `main`, no tag, no force-push of a shared branch, no release entry (DEV-3.3).
- English for code, docstrings, comments, log messages, documentation, commits and ADRs (DEV-2.1). A text for a person lives in `kartograf.messages` (`message("<area>.<name>", name=value)`: English default in ASCII, Polish variant with its diacritics, ADR-053); the CLI prints every catalog text through `cli._language.localized`, which folds the Polish letters to ASCII for the terminal (ADR-053 amendment 1); an f-string or a Polish literal outside the catalog is a defect.
- A key comes from a key file, never from a variable that holds it (DEV-13.1): the keys of the server's clients, `keys/kartograf-front.key` or the file of `KARTOGRAF_FRONT_KEY_FILE`, are read with Tuga (`config.client_keys`). CLMS credentials (`keys/kartograf-clms-credentials.key` or the file of `CLMS_CREDENTIALS_FILE`, `config.credential_source`) are read only by the Auth Proxy subprocess (`kartograf.auth.proxy`), never by the main process (DEV-13.1).
- Every HTTP request has a timeout and goes through `transport/http.py` (`download_to`, `get_with_retry`, `head_signal`: retries, backoff, atomic writes); providers have no retry loops of their own (DEV-13.2).
- UTF-8, LF, final newline (DEV-14.1). `docs/DECISIONS.md` is LF too.
- Generated files are never edited by hand: `AGENTS.md` and `llms.txt` (`kartograf commands guide --format agents|llms`), `src/kartograf/_errors.py` (`scripts/generate_errors.py`), `src/kartograf/_output_schema.py` (`scripts/generate_output_schema.py`), the tables of `docs/USAGE.md` 8.3 and 8.6 (`scripts/generate_docs.py`) and `interface/`, the snapshot of the public interfaces of Nogat AGI-4.5 (`uv run scripts/generate_interface.py`, with Nogat's `scripts/nogat_interface.py` copied byte for byte: never edit it). After a change of the catalog, the CLI, the server, the GUI's routes, `kartograf.__all__`, the settings, the error registry or a template in `src/kartograf/_data/agents/`, regenerate them; contract tests compare them byte for byte.
- A decision with alternatives is an ADR (`docs/decisions/NNNN-slug.md`, indexed in `docs/DECISIONS.md`). The change goes into `docs/CHANGELOG.md` in the same commit (DOC-7.2); the progress note, kept outside the repository (ECO-116), is updated at the end of a session (DEV-17.3).

## Rules for code

- The CLI only translates: a handler in `src/kartograf/cli/` turns flags into the arguments of one library function and prints its result. No data logic there: no validation of values, no choice of countries, sheets or campaigns, no `parent_request`, no reading of sidecars to decide (ADR-037; `tests/contract/test_cli_translation.py`).
- A command is a declaration in `src/kartograf/catalog/commands/<group>.py`. The CLI parser and the MCP tools are built from it, a data command also has its entry in `src/kartograf/data_commands.py`, and the library and `catalog` never import `kartograf.cli` or `mcp` (ADR-046).
- Command-level functions take keyword-only arguments, check their types before any network or write (`download/arguments.py`) and have no default that changes which data is chosen (product, variant, resolution, vertical CRS, area, output): a missing value is an error that names the option and its allowed values (ADR-044). The one exception is the release of a published data set, CAMELS-PL and EMODnet's sea products: `version=None` reads the newest release the registry supports (ADR-062, ADR-067), and the sidecar names the release read.
- Every exception is a `KartografError` subclass with its own registry `code` and a `reason` (ADR-049). Invalid input is `ValidationError` (a sheet code `ParseError`), never `ValueError`; validators set `option`, `options` and `allowed` (the API argument, not the flag); keep the chain with `raise ... from err`; carry facts as attributes, not in the text.
- Data messages are `Notice(level, code, text)` in the `notices` of the result (`notices.py`); the library does not print. Results are `@dataclass(frozen=True)` with the `Document` mixin (`serialization.py`): a new document is a class, a row in `tests/contract/test_json_contract.py` and a row in ARCHITECTURE 3.5; schemas `/1` only grow (ADR-046).
- Logging: `logging.getLogger(__name__)`, `%`-style arguments, never an f-string; the library does not call `print` or configure handlers (DEV-12).
- Tests: `test_<unit>_<scenario>[_<expected>]`, arrange-act-assert, recorded server answers in `tests/fixtures/`, a flag or a track needs a CLI = API scenario in `tests/contract/test_parity*.py` (DEV-10.5, ADR-037).

## Environment and commands

```bash
uv sync --locked --all-extras             # .venv, Python 3.12 or newer
scripts/gate.sh                           # the whole gate, about 9 minutes
uv run pytest tests -m "not live" -q      # offline tests; scope them with a path or -k
uv run pytest tests -m live               # network tests, on purpose only
uv run ruff format . && uv run ruff check . && uv run mypy src tests
uv run kartograf commands list --json     # run the CLI (python -m kartograf works too)
uv run scripts/generate_interface.py      # interface/ (AGI-4.5); --check: stale?
uv run python -m scripts.generate_formulas   # docs/FORMULAS.md from scripts/formula_specs.py
```

With Playwright Chromium installed and a local `kartograf gui serve` running with the default base maps, remake the USAGE screenshots with `uv run --no-sync python scripts/guide_images.py http://127.0.0.1:8065/`.

Settings and variables (`KARTOGRAF_*`, `NOGAT_*`, `NOGAT_CONFIG`, `CLMS_CREDENTIALS_FILE`): `docs/USAGE.md` 9, "Settings and directories", and `.env.example`. `KARTOGRAF_DEBUG=1` prints the traceback of an unexpected error. Timeouts are constants of the providers (`grep -rn "_TIMEOUT =" src/kartograf/providers`).

## Rules for agents of other repositories

For agents of Hydrograf, Archiwista, Retman, Obserwator and others that edit Kartograf:

- change it only on a branch from `develop` (`feat/<topic>`, `fix/<topic>`), never on `develop` or `main`; no merge into them, no push to them, no tag;
- no release entry (a new `## [x.y.z] - date` heading in `docs/CHANGELOG.md`, a new `__version__`, a tag) without the maintainer's approval; describe the change under `## [Unreleased]` and in the commit;
- before a tag the review is mandatory: `git log develop..<branch>`, the maintainer reads the diff and `scripts/gate.sh` is green; the tag comes only after the maintainer agrees;
- the machine interface of Kartograf: `AGENTS.md` and `llms.txt` (the guide for agents), `kartograf commands list --json` (commands, options, allowed values, examples), `--json` on every command (documents `kartograf-*/1`, errors `kartograf-error/1`, exit codes of the Nogat error registry) and the MCP server `kartograf-mcp` (`kartograf[mcp]`); described in `docs/USAGE.md` 8;
- `AGENTS.md` and `llms.txt` are generated (`kartograf commands guide --format agents`, `--format llms`): do not edit them by hand; the rules for work on the code are in this file.

## Code map (`src/kartograf/`)

```
__init__.py        public API (__all__): with kartograf.testing the only supported import surface (AGI-7.1)
cli/               argparse front end; handlers translate flags to library calls
catalog/           command declarations (commands/<group>.py), parser, documents, MCP tools
commands.py        parse_command, validate_command, format_command, run_command, check_command of ANY
                   catalog command (the call is read from its declaration: catalog/arguments.py)
data_commands.py   DATA_COMMANDS: the data commands with their checks, download and check calls
download/          data.py (download_data/check_data), collections.py, manager.py (sheets,
                   campaigns, versions), availability.py, laz.py, cutouts, cz_*.py, storage.py,
                   releases.py (the files of a release of a published data set: CAMELS-PL),
                   sea.py (EMODnet's seas: an ERDDAP cutout, a published tile, a coastline member by range)
sources/           registry.py (source descriptors, channels, licences), variants.py, sea.py (the pinned
                   EMODnet releases)
providers/         pl/ (GUGiK), cuzk/, corine.py, soilgrids.py: talk to one source
transport/         engines shared by products: http.py, unit_package, feature_bbox, atom, chunks,
                   zip_range (the members of a ZIP by HTTP range requests)
transform/         pinned CRS transforms (crs.py), GeoPackage writer, raster warp
core/              sheet parsers (PL-1992, PL-2000, CZ), bbox, geometry
landcover/         BDOT10k, CORINE and SoilGrids orchestration
hydrology/         hsg.py: hydrologic soil groups from SoilGrids; areas.py: true areas of raster cells
store.py           read API of the store (iter_store, read_sidecar, ...); store_*.py documents
stored_command.py  command_for_file: the command that selects a stored file again (KB-6)
script.py          generate_script: the bash/PowerShell script of a data command (ADR-063 decision 5)
bounds.py          what one call of the server may use (sheets, requests, time); answers in memory
cache/  auth/      metadata cache (SQLite WAL); CLMS Auth Proxy
mcp_server.py      MCP server on the catalog (extra mcp); guide.py generates AGENTS.md, llms.txt
server/            kartograf server (extra server): the read-only REST API /api/v1 of the catalog, OpenAPI,
                   problem documents, limits, nogat-log/1 logs, daily totals (ADR-063); keys, hosts, the request
                   limit, /health and nogat-server/1 are Tuga's layer: what every server shares belongs there;
                   nogat_logging.py is
                   Nogat's reference module, copied byte for byte: never edit it
gui/               kartograf gui serve (extra gui): the page of plans and scripts (web/: ES modules, Nogat's kit
                   and MapLibre copied byte for byte, never edited) with the server's API in one process (ADR-063)
exceptions.py  error_report.py  envelope.py  notices.py  serialization.py  config.py
attribution.py     provider lines of Nogat DEV §20 (_data/provider_lines.json; the products of G and Z in
                   _data/line_products.json; the citations of CAMELS-PL's L in _data/release_citations.json):
                   sidecars, reports, plans, ATTRIBUTION.txt (ADR-062 erratum 2, ADR-064)
_errors.py  _output_schema.py   generated; _data/agents/ holds the guide templates
testing.py         producer fixtures for consumers (DEV-10.6); a module named public (AGI-7.1):
                   PUBLIC_MODULES of scripts/generate_interface.py
```

Layers and dependencies: `docs/ARCHITECTURE.md` 2. Tests: `tests/unit`, `tests/integration`, `tests/contract` (interfaces, generated files, registry), `tests/support`, `tests/fixtures`.

## Documentation map

| You need | Read |
|---|---|
| Scope, limits, roadmap to 1.0, dependencies | `docs/SCOPE.md` 2, 3, 4 |
| Product requirements (BDOT10k layers, SoilGrids parameters, CORINE years) | `docs/PRD.md` |
| Modules and layers; source descriptors and sidecar `kartograf-meta/1` | `docs/ARCHITECTURE.md` 2, 3.1, 3.2, 3.4 |
| Store layout, `versions/`, hard links, `full_sheet/`; read API for Archiwista | ARCHITECTURE 3.3, 3.3.1; ADR-036, ADR-045 |
| JSON documents `kartograf-*/1` | ARCHITECTURE 3.5; `docs/USAGE.md` 8 |
| Flows: sheets and campaigns, WCS cutout, CZ, LAZ, land cover, collections | ARCHITECTURE 4.1 to 4.10 |
| Command catalog, errors, MCP server; adding a command | ARCHITECTURE 4.11; ADR-046, ADR-049, ADR-052 |
| Adding a source, a country, a provider or a collection product | ARCHITECTURE 5 |
| Examples, results, campaigns, CLMS, known problems | `docs/USAGE.md` 1 to 7 |
| Environment, variables, `nogat.toml`, MCP configuration | `.env.example`; USAGE 8.6, 9 |
| What Kartograf decides on numbers: gaps, resolutions, heights, which source wins (CMP-1.8) | `docs/FORMULAS.md` |
| Decisions and their errata (index at the top) | `docs/DECISIONS.md`, `docs/decisions/` |
| Changes per release | `docs/CHANGELOG.md` |
| The full list of options; the public API | `kartograf <group> <command> --help`, `kartograf commands list --json`; `kartograf.__all__` |
| The agent interface and the Nogat standard | `AGENTS.md`, `llms.txt`; https://github.com/Daldek/Nogat/tree/main/standards |

## Session workflow

1. Start: this file, the progress note, `git status`, `git log --oneline -10`. The progress note and the plans are kept outside the repository (ECO-116); the host's local agent configuration says where. Work on a topic branch from `develop` (DEV-3.1); confirm the branch; find the sections of SCOPE, ARCHITECTURE and PRD that the task touches; ask when something is unclear (DEV-17.1).
2. A change of a public interface, or across several modules, starts with an approved plan (DEV-17.4); the plan is kept outside the repository (ECO-116).
3. Write the test first for a defect (offline, a recorded answer as the fixture), then fix it; run the offline suite, because nothing else may break. A download defect: find the provider, then the shared transport (`transport/http.py`), not a retry in the provider.
4. Commit in small steps, each with its documentation, after `scripts/gate.sh` is green; the CHANGELOG entry goes under `## [Unreleased]`.
5. End: update the progress note (state, what is in progress with file and context, the next steps; DEV-17.3) and the CHANGELOG (DOC-7.2).
6. A need in another project is a GitHub issue there, labelled `request`; change only this repository (DEV-17.5).

## Cross-project context

The place of Kartograf in the ecosystem, its dependencies and consumers: https://github.com/Daldek/Nogat/blob/main/ecosystem.yaml (entry `Kartograf`). Hydrograf uses its library, Archiwista reads its store, Retman reads its catalog, Hydraulik calls its CLI, Hydrolog reads its files, and Obserwator shares the store design without importing it.

## Deviations

- DEV-7.3: mypy checks `tests/` with an override that allows unannotated test functions (`[[tool.mypy.overrides]]` for `tests.*` in `pyproject.toml`).
- AGI-3.8, AGI-5.1: no `kartograf mcp`; the console script `kartograf-mcp` starts the server (ADR-052, decision 10).
- AGI-4.1: the domain JSON Schemas are not published in `src/kartograf/schemas`.
- DEV-12.2: no `--verbose` and no `KARTOGRAF_LOG_LEVEL`; `--quiet`/`-q` drops the progress bar and the status lines of stdout, and `KARTOGRAF_DEBUG=1` lets every library record through and prints the traceback of an unexpected error.
- DEV-13.1: on macOS the CLMS Auth Proxy still reads the Keychain item `clms-token` when there is no key file; `config show` does not report it.
- DEV-13.7, DEV-16.2, DEV-3.6, DEV-4.2: `SECURITY.md`, `CONTRIBUTING.md`, `docs/CLA.md`, `CONTRIBUTORS.md`, the GitHub rulesets and the single author identity of the history are not in place yet.
- REL: the distribution is `kartograf`, not `nogat-kartograf`; no `server.json` yet.
