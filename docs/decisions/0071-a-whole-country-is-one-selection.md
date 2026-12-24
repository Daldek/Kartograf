# ADR-071: A whole country is one selection of every download command

**Date:** 2026-12-24
**Status:** Accepted
**Amends:** [ADR-042](../DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) (D2) and [ADR-043](../DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd) (errata 3 and 4: the area limit)
**Standard:** Nogat 1.12: ERR-1 (`unsupported`), AGI-4.2 (`items`), DEV-10.1 (offline tests)

**Context:** `--whole-country` was an option of five groups, for the products with a national file. In the others it was
an unknown option, and a product of the five without such a file refused it as invalid input. BDOT10k has no national file: GUGiK
publishes one package per county, 380 of them, and the area limit (100 files, 10 GB) refused the whole of Poland, so a
user had to split it by hand ([issue #5](https://github.com/Daldek/Kartograf/issues/5)).

**Options considered:**
- (a) A larger area limit, or an option that lifts it. A too large area drawn by mistake would download for hours -
  rejected.
- (b) One GeoPackage of the country, merged by Kartograf. It would be a second copy of 54 GB that has to be built again
  after every change of a county, and the store would no longer say which county it has - rejected.
- (c) `--whole-country` of every product made of unit packages (3D models, EGiB, BDOO). Trees alone have up to 25 GB per
  county; nobody asked for it - rejected for now.
- (d) The packages of every county, one file each, for BDOT10k only (chosen).

**Decision:**
1. **One meaning.** Every `download` command has `--whole-country`: the whole country instead of an area. It is served by a
   national file or, for BDOT10k, by the packages of every county.
2. **A refusal, never a part.** A product without it raises `UnsupportedError` (`unsupported`, exit code 15, reason
   `no_whole_country`) before any request; `details.options` names the areas and units it takes. The catalog says
   which products take it (`applies_to`); in a group without one the option is no alternative of the area (`one_of`).
3. **BDOT10k.** The counties are those PRG returns for the extent of Poland. The files, their names and
   their sidecar `request` are those of `--teryt`, so counties downloaded earlier are reused; `extra.parent_request` is
   `{"whole_country": true, "countries": ["PL"]}`. The archive (`--year`) works in the same way.
4. **Resuming is the default mode.** A county with a local version is not asked again, so the same command goes on
   after an interruption or a failure. There is no state file.
5. **The disk instead of the limit.** The limit of an area does not hold. The size of every package to download is asked
   by `HEAD`, and one `whole_country_size` notice gives the number, the bytes and the disk space, in `--check` too. A run
   compares the space with what is free at its target and refuses (`validation_error`, as a cutout does) before
   the first transfer. A GeoPackage is counted as 3.0 times its package: the 380 packages of
   December 2026 have 18.2 GB and their GeoPackages 54.4 GB (1.9 to 4.1 in one county). Chosen layers make it an upper
   bound, so it is told and not enforced.

**Erratum 1 (2026-12-24):** a public server, one with a file of its clients' keys or a GUI that names an operator, does not
make the plan of decision 5: 380 requests to GUGiK for one call of a visitor. It answers `forbidden` with the reason
`whole_country_plan` and the hint to run the command at home; a direct script of such a line is refused too. A server of
one's own makes it.

**Consequences:** `--check` of the whole country makes 380 `HEAD` requests, eight at a time. A plan of a server does not show the free
space of its machine. A plain write (`--output-dir`) is not resumed, because its existing files are a conflict. A product
that gains a national file or unit packages for the country changes its catalog declaration and this table of refusals, not
the meaning of the option.
