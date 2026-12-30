# Changelog

All significant changes to the project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
the project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.20.1] - 2026-12-30

### Fixed

- **Cutouts of the Czech DMR 4G (5 m) and DMP OK (0.5 m) lie in the right place**
  ([ADR-024](DECISIONS.md#adr-024-reprojection-of-cz-content-only-locally-no-imagesr--native) erratum 4). CUZK's image services
  of the two models hold their cells beside their own place: DMR 4G 0.65 m to the west and 1.12 m to the south, DMP OK 0.15 m
  and 0.12 m. Kartograf took the place from the service. Now a cutout in EPSG:5514 on whole cells equals CUZK's sheet files
  bit for bit. DMR 5G, DMP 1G and the cutouts of GUGiK have no such displacement. **Files to renew**, made by any earlier
  version; a download that uses one says so (`Warning:` `older_computation`):

  | In the store | What |
  |---|---|
  | `nmt/cz_dmr4g_bpv/bbox/`, `nmt/cz_dmr4g_evrf2007/bbox/` | DMR 4G cutouts (`--cutout`), in every CRS |
  | `nmpt/cz_dmpok_bpv/bbox/`, `nmpt/cz_dmpok_evrf2007/bbox/` | DMP OK cutouts, in every CRS |
  | `nmt/cz_dmr4g_bpv/`, `nmpt/cz_dmpok_bpv/`: directories named by numbers, as `760/5518/` | TM33 tiles in Bpv |
  | `nmt/cz_dmr4g_evrf2007/`: directories named by numbers | only TM33 tiles made before 0.8.0 (no `extra.http` in the sidecar) |

  Run the command that made the file again with `--force`. The coordinates in the name of a cutout are its `--bbox` in the
  CRS of the file: `kartograf elevation download --product nmt --country cz --cutout --bbox=<the four numbers, with commas>
  --crs <CRS of the file> --horizontal-crs <the same> --vertical-crs EVRF2007 --resolution 5m --root ./data --force`. The new
  file takes the place of the old one, which stays under `versions/`. Results made from such a file (a mosaic, a catchment)
  need making again. **Not affected:** SM5 sheets (`CTES96`) and the other TM33 tiles in EVRF2007, which are CUZK's own files.
- **A Czech cutout of several requests no longer fails when all of them have come** (`inconsistent input resolutions`): the
  service writes the extent of an answer with noise in its last digits, and Kartograf now writes the grid it asked for. An
  answer on another grid is an error.
- **An area of vector features that failed goes on where it stopped.** One refused page of a large ZABAGED area lost all pages
  before it. They are kept for 24 hours, as the parts of a cutout are, and the same command asks only for the rest
  (`cutout_parts`). This holds for every area read page by page from a WFS or an ArcGIS service; `--force` asks for all.

## [0.20.0] - 2026-12-29

### Changed

- **The MCP server without `--allow-dir` no longer reads any path** ([USAGE 8.6](USAGE.md#86-mcp-server)). A call may name paths
  in the default store and in the directory the server was started in, which is the project for a client that works in one; the
  home directory, one above it and `/` do not count. Any other path is `forbidden`. **What to do:** when a call is
  refused, start `kartograf-mcp` with the options its `hint` gives, for example
  `--allow-dir /srv/maps --allow-dir /srv/data/kartograf`. A server that has `--allow-dir` works as before.

### Security

- **`script generate` checks a saved plan more strictly, and its direct script replaces no file by itself**
  ([USAGE 1.15](USAGE.md#115-scripts-for-another-machine-script-generate),
  [ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) erratum 6). **Update a `kartograf server` and an MCP
  server to this version.** On the command line, in the library, over MCP and on the server alike:
  - the files of a saved plan come over `https` from a source Kartograf knows, under names that do not start with a dot;
  - the home directory itself is no target;
  - the script leaves a file that is already there, unless the person runs it with `--force` (PowerShell: `-Force`). Before,
    it replaced the file.

  A file of a line's own plan at an address that is not known is left out (`unknown_address`).
- **A `.geojson` or `.json` area file is read as GeoJSON only.** A file of another format under that name is
  refused before GDAL reads it in that format.
- **The Kartograf script and the hint of a missing extra name the commit** Kartograf was installed from, in place of the
  release tag, which can be moved to other code. Without a recorded commit they name the tag, as before. `llms.txt` and
  [USAGE](USAGE.md) say that `kartograf` on PyPI is another project's.

## [0.19.0] - 2026-12-27

### Added

- **`elevation download --resolution 5m` gives the 787 sheets that GUGiK published only as a list of points**
  ([ADR-079](decisions/0079-sheets-published-only-as-points-are-written-as-grids.md), [USAGE 1.1](USAGE.md#11-nmt-nmpt-orthophoto-laz-poland)). They have an `ASCII XYZ
  GRID` record of 2018-2020 and no ASC grid, and the download said that there is no data for them. It writes the points
  as an ASC grid of the same cells and heights, from the archive in the store when it is there, and says so
  (`sheet_from_points`); the sidecar names the archive and its SHA-256 and has the attribution of processed data. A sheet with
  a grid of GUGiK is taken from the grid, as before. An answer "no data" kept in the metadata cache holds for up to seven
  days; `--force` asks again.

### Changed

- **The sheets of a large outline are found in seconds.** `find_sheets_for_geometry`, `sheet find --geometry` and every `--geometry`
  request of sheets measured each sheet on the frame against the whole outline: 24,341 sheets for the basin of the Odra took four and
  a half minutes, now three seconds. The sheets are the same.

## [0.18.0] - 2026-12-27

### Added

- **`soil hsg --summary` says how its areas are measured**: `area_method` is `"ellipsoidal"` in `kartograf-download/1`,
  beside `summary` (Nogat DAT-5.3); it is `null` in a document without a `summary`. No number changes. `soil hsg` has
  `computation_version` 6 for the new field, so a stored HSG raster is computed again, once, from the local inputs and with the same classes.
- **The HSG raster and the GeoPackages that Kartograf writes hold the id of their schema**, `kartograf_schema`
  (`kartograf-hsg-raster/1`, `kartograf-features/1`; Nogat DAT-6.4, [USAGE 8.1](USAGE.md#81-json-documents-and-commands)). Stored files stay as they
  are. A GeoPackage of an area that is fetched again is a new version once, also where no feature changed.
- **A PL cutout (`--cutout`) that fails keeps what it has.** GUGiK's WCS gives an area in many requests, one after another; when
  one failed three times, all the parts before it were deleted, a quarter of an hour of them for 3 x 3 km. They stay for 24 hours now in
  `<cache_dir>/kartograf/parts`, and the same command asks only for the rest; `--force` asks for everything. The notice
  `cutout_parts` says how many there are. Heights and images alike.
- A PL cutout prints a line for each part that is done (`[3/12] part of the cutout`), and `--check` of a cutout of heights tells the number of
  requests and their time (`cutout_size`), which only the download did.
- **A plan warns of a cutout of heights that the download will refuse** (`cutout_coarser_edition`,
  [ADR-035](DECISIONS.md#adr-035-pl-cutouts-from-gugik-wcs-with-a-prg-land-mask) erratum 5). GUGiK's WCS gives the newest flight, in many
  places a 5 m grid, and a 1 m cutout is refused there; `--check` said it was to be downloaded. The plan reads the answer of the sheet
  index that an availability report of the area left in the cache; without it the plan is silent, as before. The rows
  of `elevation availability` say it as `cutout_refused` ([USAGE 1.7](USAGE.md#17-availability-report-elevation-availability)).
- **A combination of the availability report names the sheets that only other years have** (`sheets_other_years`,
  [USAGE 1.7](USAGE.md#17-availability-report-elevation-availability),
  [ADR-077](decisions/0077-availability-of-images-and-of-unit-packages.md) amendment 1). `complete` counts land alone, while a
  download of one year stops at a sheet of the sea or abroad that the year does not have; now the report says so first.
- **`commands schema --form` of `elevation download` and `imagery download` lists the calls the command takes**
  (`combinations`, [USAGE 8.4](USAGE.md#84-command-catalog),
  [ADR-078](decisions/0078-the-calls-a-download-takes-are-rows.md)): for each product and country which resolutions, height
  systems, formats, sheet systems and cutouts go together and which rows take years, so a form offers no call that is
  refused. An option that takes a value for each country says so (`per_country`).
- **`commands schema --form` gives each option a label**, its name for a person, in English (`label`) and in
  Polish (`i18n.pl.label`): `bbox` is "Rectangle" and „Prostokąt”. A form shows it in place of the name, which
  stays the key.
- **`kartograf imagery availability`, `landcover availability` and `models3d availability`** ([USAGE 1.7](USAGE.md#17-availability-report-elevation-availability),
  [ADR-077](decisions/0077-availability-of-images-and-of-unit-packages.md)) say what exists before a download: for the Polish orthophoto the years,
  sheet systems, pixels and colours with a full set of sheets; for BDOT10k with its archive, BDOO, 3D buildings and trees the
  releases and formats, the units that have a package, its size and its date. In Python `check_availability(product="orto")` and
  `check_unit_availability`. The document is `kartograf-availability/1`; its `vertical_crs` is `null` for data without heights.
- A combination of every availability report has three more fields: `color`, `lod` and `segment`, the segment of the store that a
  download writes into.
- `elevation download --prj` with `--output-dir` writes `<sheet>.prj` beside each ASC sheet of NMT and NMPT, the coordinate
  system that an ASC grid does not name ([USAGE 1.12](USAGE.md#112-plain-files-or-the-store---output-dir---root)). A store does not change.
- The plan of the SHP package of the current BDOT10k and of `--keep-raw` has the size of the ZIP (`fetch.size_bytes`). The
  GeoPackage that Kartograf merges has none, because it is not a file of the source.
- **The catchments of ČHMÚ's gauges:
  `kartograf hydro download --product camels --country cz --whole-country`**
  ([USAGE 1.14](USAGE.md#114-camels-pl-catchments-and-gauging-stations-poland),
  [ADR-076](decisions/0076-camels-cz-a-shapefile-kept-whole.md)). The shapefile of CAMELS-CZ, read out of its ZIP on Zenodo
  (40 MB of 707). Its five files are one version: `extra.companions` of the sidecar of the `.shp` names the
  others. The licence is CC BY-NC 4.0: no commercial use.
- **CAMELS-PL 2.2.0** (Zenodo record 24725254) is read by `hydro download --product camels`, and is the release
  without `--release`. Its catchments and gauging stations are those of 2.0.0 and 2.1.0, so a stored version stays
  the current one without a request ([ADR-062](decisions/0062-camels-pl-catchments-and-gauging-stations.md) erratum 3).
- **`describe_segment` names a segment in Polish too** (`SegmentInfo.name_pl`, also in `store overview
  --json`), beside the English `name`, which stays. The Polish names of the Czech, Estonian, Finnish,
  Latvian, Lithuanian and Slovak data sets say in Polish what they hold and of which country, and a
  resolution has a decimal comma.
- **The plan of `--check` names the size of the files it would download from GUGiK** (`fetch.size_bytes`): sheets, LAZ tiles
  and unit packages, by one `HEAD` each. A plan of more than 100 such files stays without sizes, and so does a file whose
  server does not answer. However slow the server is, sizes hold a plan for half a minute at most.
- **The sidecar of a LAZ tile names its survey work** (`extra.source.survey_work_id`, `nr_zglosz` of the index), as the
  sidecar of a sheet and the availability report do; `LazTile` has `survey_work_id`. A tile stored before keeps its sidecar.
- **Every document has a JSON Schema in the package** (`kartograf/schemas/`, AGI-4.1), the sidecar's among them.
- **`kartograf-replica.json` makes a root a read-only copy of a store (DAT-8.1,
  [ADR-075](decisions/0075-a-broken-current-version-is-an-error.md)).** Every write refuses it (`conflict`, `replica`) before any
  request. `store overview` has it in `replica`.
- **`store list` says which version is current** (`current`) and whether the link at the standard path holds it; in the
  library `current_version` (DAT-8.2).

### Changed

- **`kartograf server` counts availability reports by a limit of their own**: `availability_limit`, 60 per `plan_window`
  (`KARTOGRAF_AVAILABILITY_LIMIT`, reason `availability_limit`). They used up `plan_limit`, so a person who looked at
  several areas could not plan. The server of a front needs it set for the whole traffic, as `plan_limit`.
- **The availability report of a rectangle in degrees or in PL-2000 is of the rectangle itself, as the download is**
  ([ADR-058](decisions/0058-geometry-requests-select-by-features.md) erratum 2). It was of its envelope in EPSG:2180, where such a rectangle is
  turned. For `--bbox` in EPSG:4326 and EPSG:2176 to 2179, of NMT, NMPT and the orthophoto, these numbers change:
  `area_m2`, `land_m2`, `full_m2` and the `full_m2` of campaigns are smaller (by 1 to 9 % in the areas compared, about 12 % for a square at the
  edge of the country, more for a long rectangle); `sheets_full`, `sheets_partial`, `sheet_records` and `sheets_other_years` lose the sheets that only the envelope reaches, and a year that
  has only such sheets loses its row; `complete` can become true and `uncovered_m2` smaller. `bounds` stays the envelope. A rectangle in EPSG:2180
  or in a Czech CRS, a sheet, a geometry, point clouds and Czechia do not change.
- **New sidecars and documents have the names of Nogat's data model
  ([ADR-074](decisions/0074-new-sidecars-have-the-names-of-the-data-model.md)).** Stored files stay as they are and are read as
  before. A program that reads a sidecar itself reads both forms; `read_sidecar` gives one, with `bbox_crs` and `version`
  beside the new names in `request`.

  | Before | Now | Where |
  |---|---|---|
  | `"provider": "GUGiK"` | `"GUGIK"` (`PGW`, `CAMELS`, `CLMS`, `EMODNET`, `MARU`) | sidecar, plan, `list-sources` |
  | `version` | `release` | `request` of a sidecar |
  | `bbox_crs` | `crs` | `request`, `extra.parent_request`, `sheet find`, `elevation availability` |
  | `EPSG:5861`, `EPSG:5714` | `LAT`, `MSL` | `vertical_crs` of a sidecar |
  | `extra.attribution`, `extra.terms_notice` | `attribution`, `terms_notice`, in every sidecar | sidecar |
  | `2026-10-18T12:00:00+00:00` | `2026-10-18T12:00:00Z` | every document |
- **A new raster of heights has both its systems (`EPSG:2180+9651`).** This holds for the cutouts of GUGiK and every GeoTIFF of ČÚZK;
  the cells do not change. `to_epsg()` of rasterio gives `None` for such a file: take the horizontal part of the CRS. A raster
  that `--force` fetches again is a new version once.
- **A broken current version is `data_error` (`broken_version`)**, where an older one was used with a line in the log. The error
  names the directory: restore it, or run the command with `--force`, which writes the version again.
- `store list` names a stored file of another size than its sidecar says (`size_mismatch`).
- **Every request to a provider names Kartograf and its address** (DAT-9.3, Nogat's `nogat_http.py`), SoilGrids, CORINE and ČÚZK among them. A 408 is
  sent again; a provider that asks in `Retry-After` for more than a minute is not asked again (it was, after a minute).

### Removed

- **The old names of commands and options**, which 0.17 took with a warning (their table stands under 0.16.0): they are unknown options
  and commands now, in the CLI, the library, MCP and REST. `--bbox` needs `--crs`, `--check` writes no plan file (`--check
  --json > FILE`), and `config show --json` has `settings` without `keys`.

### Fixed

- **`ATTRIBUTION.txt` no longer says that the data were processed when nothing was changed.** The line of every file of GUGiK and ČÚZK ended
  „dane przetworzone”, also for a sheet that a direct script had only downloaded. A file as its provider publishes it (a sheet, a LAZ tile,
  a package) now has „pliki w postaci opublikowanej przez GUGiK, bez zmian” (or „przez ČÚZK”) in `ATTRIBUTION.txt`, in the sidecar and in
  the `attribution` of plans and results; a cutout, a converted raster and a merged GeoPackage keep „dane przetworzone”
  ([ADR-064](decisions/0064-provider-lines-of-gugik-soilgrids-and-cuzk.md) erratum 1). Files written before keep their line: to correct
  an `ATTRIBUTION.txt`, delete it and download again. A program that processes such files and carries on their lines has to write
  „dane przetworzone” for its own product.
- **`--check` with `--country auto` says so too:** the plan (`kartograf-plan/1`) has a new key `failed` with the countries that could not be
  checked, by the same rule: status `partial`, exit code 10, unless the country has no data there. It was a warning and 0. A direct script
  names such a country among the files it leaves out. Plans saved by an older version are read as before.
- `elevation availability` for LAZ and chosen years judges a year by the newest tiles of all years, as the download does: it gave a command
  that the download refuses. `cutout_refused` is `null`, not `false`, when the chosen years leave out older flights.
- A download by a plan of every flight of a range lists the flights already in the store in the sidecar too, and calls no full flight of
  the range one outside it. A version found broken after the plan is told as broken, not as a failed download. A sheet served from the store
  while the index is down says when its link leads to a flight outside the range.
- **The availability report proposes no LAZ download that is refused.** `download_hint` of a year is empty when it leaves out a tile
  that other years have (`sheets_other_years`), and the last line proposes the newest complete year without such tiles.
- A shapefile in capitals (`AREA.SHP`, `AREA.PRJ`) is read on Linux. A GeoPackage names its coordinate system by its WKT 2 or its
  organization, not by the key of its row, and a file that is no GeoPackage is a `validation_error`, not an internal error.
- The search of PL-2000 sheets refuses a coordinate system outside Poland and a zone other than 5 to 8. A sheet code of the
  500k series may be written in small letters (`n-34-a`), and a code of no system given with the system 2000 is
  not called one of PL-1992.
- `hsg_from_rasters` refuses a `pixel_m` that is no number and an input without a coordinate system, and `hsg_statistics` a raster
  whose latitudes lie beyond the poles: its areas were `NaN`.
- `store overview` of a directory that is no store warns of it (`not_a_store`); it listed its folders as segments without a
  word.

## [0.17.0] - 2026-12-26

**Who has to do something again:** those who take the preview of CORINE. Add `--format PNG` (in Python `format="PNG"`) for 2018, 2012, 2006
and 2000.

### Changed

- **CORINE without a CLMS account says so** ([ADR-036](DECISIONS.md#adr-036-versioned-store) erratum 5). A request without `--format` is the
  GeoTIFF. Without the key file it ends before any request with `forbidden` (exit code 12, reason `missing_credentials`), and the message
  names the file and the way without an account. Kartograf took the preview, a picture, and mentioned the key in a notice only; when the
  server of the preview refused, all that was left was its HTTP 403. A key file that cannot be used is `invalid_credentials`. The
  preview is `--format PNG`, with an account or without. A GeoTIFF in the store still needs no key.

### Added

- **[FORMULAS](FORMULAS.md): what Kartograf decides on the numbers of its providers** (Nogat CMP-1.8): the
  codes of gaps, resolutions, units and heights, and which of two sources wins. Each declaration is
  checked against a piece of a provider's file, and the computations left to PROJ, GeographicLib and
  GDAL each have a smoke test. No result changes.
- **Stored files are read by the present names of Nogat's data model too (DAT-1.1, DAT-10.1).** `read_sidecar`,
  `iter_store`, `command_for_file` and the provider lines take a sidecar with the provider's id (`GUGIK`),
  `release` and `crs` in `request`, a system of heights by its key and the lines as arrays, and give the same
  as for today's names. `file_footprint` takes a raster with both systems (`EPSG:2180+9651`), and versions are
  ordered by moments, not by their texts. Kartograf writes the names it wrote.
- **FORMULAS has the soil formulas of `soil hsg`** (Nogat CMP-1.1): the USDA texture class, its hydrologic
  soil group and its saturated conductivity, each with its sources, units, ranges and conventions, and a
  card in `formulas/`. The first two are Hydrolog's too and give the same classes and groups for whole
  amounts in g/kg. No result changes.

### Fixed

- **Soil input that is none is refused** (`ValidationError`), as Hydrolog refuses it: `classify_usda_texture`
  gave a class to a negative or infinite amount, NaN, text or `True`, and `loam` to three zeros;
  `hsg_from_rasters` and `soil hsg` gave a group to a cell with a negative amount that is not the
  nodata value of its raster. **Migration:** give a raster its fill value as the nodata tag.
- **Percent with decimals on a limit of the USDA texture classes have the class of the Soil Survey
  Manual** ([ADR-025](DECISIONS.md#adr-025-texture---hsg-mapping-and-the-canonical-usda-triangle-070-audit)
  erratum 4): 5.4 % clay with 87.7 % sand and 6.9 % silt is loamy sand; `classify_usda_texture` said
  sand, by the rounding of the binary values. Whole amounts keep their class, so no raster of `soil hsg`
  from SoilGrids changes.

## [0.16.3] - 2026-12-26

A patch for stores on Windows. On Linux and macOS nothing changes.

**Who should look for damaged files:** those who downloaded into a store on **Windows** with a release from 0.8.0 to 0.16.2. A plain
directory (`--output-dir`) is not touched.

- **What came out wrong:** a file whose last byte is 0x1A lost that byte when it was stored, so about one file in 256 of the formats that
  can end so: GeoTIFF, LAZ, GeoPackage. Text files (ASC, XYZ, GML) and ZIP packages do not. The sidecar has the size and the
  checksum of the whole file.
- **How to find the files:** no command reads a whole store. This does, in PowerShell; put the root of the store in place of `STORE`. It
  compares the sizes, changes nothing and names each version to fetch again.

  ```powershell
  @'
  import json, sys
  from pathlib import Path
  checked = 0
  for sidecar in Path(sys.argv[1]).glob("**/versions/**/*.meta.json"):
      data = sidecar.with_name(sidecar.name.removesuffix(".meta.json"))
      size = json.loads(sidecar.read_text(encoding="utf-8")).get("size_bytes")
      if data.is_file() and size is not None:
          checked += 1
          if data.stat().st_size != size:
              print(f"{data}: {data.stat().st_size} of {size} bytes")
  print(f"{checked} files checked")
  '@ | uv run --no-project python - STORE
  ```

- **What to do with them:** install this release and repeat the command that fetched the file, with `--force`. An earlier release cuts
  the file again. `kartograf store sidecar --data-file FILE` shows what was asked for (`request`). Since 0.12.0 a command that meets
  such a file stops with `broken_version`; what was computed from it with an older release should be computed again.

### Fixed

- **On Windows a stored file keeps its last byte.** The file was opened for writing as text to flush it to the disk, and Windows then cuts
  a last 0x1A (Ctrl+Z) off. Releases from 0.8.0 are affected.

## [0.16.2] - 2026-12-26

**Who has to do something again, with any earlier release:**

- **Download:** those whose CORINE GeoTIFF with a key of CLMS ended with `CLMS API error: 201`, and those who use the CORINE preview (PNG)
  of an area so large that its longer side has 4096 pixels.
- **Look at the edition:** those who ran a plan of BDOT10k with `--keep-raw` that held only the ZIP package. The run may have put a newer
  edition of the data file beside it in the store; the one before is still there, among the versions.
- **Look at the exit code:** scripts that use `--country auto`. When the file of one country could not be made and the other one was saved,
  the code is 10 (`partial`), not 0; in Python `report.ok` is `False`. Runs that ended with 0 and
  the warning `auto_partial_success` may lack a file.

Every other file stays as it is.

### Fixed

- **A cutout of the Czech surface model at 0.5 m (`nmpt`, DMP OK) works again**
  ([ADR-041](DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report) erratum 8). CUZK removed the service it came from, so
  every earlier release ends with an HTTP 404. It comes from the service `dmp`, which gives the same heights: compared pixel by pixel with
  the published sheets at three places. Cutouts made before stay valid.
- **A service that CUZK removed is named as such**, with the way to the same data: the sheet files (`--sheet`) or the point cloud. It was a
  bare HTTP 404.
- **`--country auto` tells when the file of one country is missing**
  ([ADR-023](DECISIONS.md#adr-023-cuzk-engine-cz-crs-policy-and-evrf20075621-stage-1) erratum 3). When one country was refused or failed and the other was saved, the command ended with 0 and
  a warning. It ends with the status `partial` (exit code 10) and lists the country among the failed `items`; `report.ok` is `False`. A
  country that has no data in the area still gives 0 with the warning. `--check` is unchanged.
- **CORINE as a GeoTIFF with the key file of CLMS can be downloaded.** CLMS answers an accepted request with 201, and Kartograf took
  everything but 200 for a failure, so the download always ended with `CLMS API error: 201`. Read in the code of the server; not tried with
  an account. A refusal while Kartograf waits for the file (401, 403, 404) ends the command at once, not after ten minutes as a timeout.
- **A plan of the raw BDOT10k package alone leaves the data file.** With `--keep-raw`, where the store had the data file and lacked only the
  ZIP, the run of the plan replaced the data file by the newest edition too.
- The CORINE preview of a large area keeps its shape: only the longer side was limited to 4096 pixels when both had to shrink, so 600 by
  100 km came out stretched.

## [0.16.1] - 2026-12-26

A patch for the summary of soil groups, areas in both countries and rectangles in degrees, with a fast availability report.

**Who has to do something again, with any earlier release:**

- **Compute:** those who took the areas or shares of `soil hsg --summary` with `--output-dir`. They were of a larger raster: run it again.
  The HSG raster of a store is computed again by itself at the next `soil hsg`; one written by 0.16.0 keeps its classes.
- **Download:** those who took PL-1992 sheets for a line that runs along the meridian 19°E, because the western sheets may be missing,
  and those who gave the area as a geometry file in S-JTSK with heights (`EPSG:5514+8357`), if up to 1 m matters.

Every other file stays as it is.

### Changed

- **The availability report of a large area takes seconds, not minutes**
  ([ADR-041](DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report) erratum 7,
  [ADR-056](decisions/0056-shared-index-answers-and-refresh-ttl.md) erratum 2): NMT of 800 km² in about 10 s
  (before: 189 s), 225 km² in about 6 s (42 s), and 1 to 2 s when it is asked again. The report is the same to the
  square metre: it still counts on a 1 m grid, without going through its pixels. GUGiK gets no more requests, at most
  four at a time, and the border of the country (2 MB) is fetched once, not for every area.

### Fixed

- **`--country auto --cutout` with `--output-dir` works for an area across the border**
  ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) erratum 3). The images of both countries had one name, so
  the command always stopped with `conflict`, `duplicate_output_name` (exit code 4). They are `pl_<coordinates>.tif` and
  `cz_<coordinates>.tif`. An image of one country and a store keep their names.
- **The archives of a rectangle in degrees (`--format`, `--bbox` with `--crs EPSG:4326`) are those of the sheets it meets**, as
  the grid already was ([ADR-058](decisions/0058-geometry-requests-select-by-features.md) erratum 1). They were taken by its envelope
  in EPSG:2180, where such a rectangle is turned, so a small one near the edge of a sheet could download the neighbour too.
  When only the neighbour has an archive of a year, the availability report gives no command for it.
- A plan of archives right after the availability report of a rectangle in degrees reads the answer of the report; it mostly asked
  the index again, because the cache keeps the area in whole millimetres.
- **`soil hsg --summary` with `--output-dir` gives the areas of the area asked for.** It counted the whole raster of SoilGrids,
  which reaches beyond it: 49 ha for a rectangle of 500 m (25 ha), 28 % too much for one of 2 km, and the shares of the
  groups were those of the raster. The raster itself and a store were not affected. `soil hsg` has `computation_version` 5, so a
  stored raster is computed again at the next run. **Releases up to 0.16.0 are affected:** run such a summary again.
- **The coarser grid of a PL cutout (`extra.grid.coarser_percent` of its sidecar) is a share of the heights alone.** Cells without
  data, such as those outside the land mask, counted as fine ones: a cutout with a fifth of land, all of it a 5 m grid,
  had 17 % for 100 %. The heights are the same. A sidecar written before keeps its number.
- A line along the meridian 19°E takes the PL-1992 sheets on both its sides, as along any other edge; it took the eastern ones.
  An area downloaded for such a line may lack the western sheets.
- A geometry file in S-JTSK with heights (`EPSG:5514+8357`) goes by the same Czech operation as one without; its place in EPSG:3045 and
  EPSG:4326 was up to 1 m beside. `hsg_from_rasters` takes rasters and a grid both in S-JTSK, which it refused.

## [0.16.0] - 2026-12-25

### Added

- **BDOT10k of the whole of Poland in one command:
  `kartograf landcover download --product bdot10k --whole-country`
  ([USAGE 1.5](USAGE.md#15-land-cover-soils-hsg-cache),
  [ADR-071](decisions/0071-a-whole-country-is-one-selection.md),
  [#5](https://github.com/Daldek/Kartograf/issues/5)).** It downloads the package of every county of PRG
  (380, about 18 GB; 54 GB as GeoPackages), without the limit of 100 files and 10 GB of an area. Run
  again after an interruption or a failure, it downloads only the missing counties. `--check` lists the
  counties and gives the bytes to download and the disk space; a run without that space, or without
  room in `TMPDIR` for the merges, stops before its first transfer. `--year` does the same for a yearly
  archive. A public `kartograf server` does not make this plan (403, `whole_country_plan`): it asks
  GUGiK for the size of every package.
- **`--whole-country` in every `download` command**, with one meaning. A product that is not offered
  for a whole country refuses it with `unsupported` (exit code 15, `no_whole_country`) and names the
  areas and units it takes ([USAGE 1.8](USAGE.md#18-boundaries-cadastre-3d-building-models-and-the-bdot10k-archive)).

### Changed

- **The first plan of many sheets takes seconds, not a minute or more
  ([ADR-056](decisions/0056-shared-index-answers-and-refresh-ttl.md) erratum 1).** `--check`, `check_data`, a
  plan of `kartograf server` and a direct script ask the GUGiK index for the NMT and NMPT sheets of a 10 km
  square in one request, resolve four sheets at a time, and the metadata cache no longer waits for the disk
  after each sheet. Measured with an empty cache: 90 sheets of NMT in 9 s (before: 101 s), 81 sheets of the
  orthophoto in 12 s (71 s). The plan is the same.
- **The plan of the Czech orthophoto of an area reads the list of all sheets once.** `imagery download
  --product orto --country cz --check` read ČÚZK's service feed, 23.7 MB, again for each sheet of the area. 25
  sheets through a server's cache took 34 s, before 131 s.
- **The names of commands and options follow the convention of the ecosystem (Nogat AGI §3,
  [ADR-072](decisions/0072-old-names-live-for-one-minor-release.md)).** The old names work until 0.18.0 and warn with
  `deprecated` ([USAGE 8.5](USAGE.md#85-command-layer)). An option has one name in the CLI, the library, MCP and REST.
  `interface/cli.json` lists every old name with `replaced_by` and `removed_in`.

  | Old | New | Where |
  |---|---|---|
  | `store entries` | `store list` | the command, its MCP tool |
  | `--bbox-crs` | `--crs` | every command with `--bbox` |
  | `--bbox` without a CRS (EPSG:2180) | `--bbox` with `--crs` | the CLI |
  | `--min-year`, `--max-year` | `--years 2018-2022` | `elevation download`, `imagery download`, `elevation availability` |
  | `--min-density` | `--min-points-per-m2` | `elevation download` |
  | `--version` | `--release` | `hydro download`, `sea download` |
  | `--path` | `--data-file` | `store sidecar` |
  | `update` (`upgrade`, `force`) | `upgrade`, `force` | MCP, REST and the library, every command that downloads |
  | `-r`, `-d`, `-p`, `-f`, `-w` | `--resolution`, `--depth`, `--property`, `--format`, `--workers` | the CLI |
  | `sheet parse CODE` | `sheet parse --sheet CODE` | the CLI |
  | `--details` | `--verbose` | `elevation availability` |
  | `--check --plan FILE` | `--check --json > FILE` | the CLI, every command that downloads |
  | `keys` of `config show --json` | `settings`, a list | `kartograf-config/1` (no warning) |

  **Before 0.18.0:** change scripts and stored calls. `--years` takes a year, a range (`2018-2022`), a range open at one
  end (`2018-`, `-2022`) and a list of them without a gap. A line that Kartograf writes (`commands format`, hints, scripts)
  always names `--crs`, and `run` of `kartograf-command-line/1` has `upgrade` or `force`, no `update`.
- **BREAKING: the command line behaves as in every tool of the ecosystem (Nogat AGI §3,
  [ADR-073](decisions/0073-the-command-line-behaves-as-in-every-tool.md), [USAGE 8.1](USAGE.md#81-json-documents-and-commands)).**
  - The flags `--json`, `--lang`, `-v`/`--verbose`, `-q`/`--quiet`, `-V`/`--version` and `-h` stand before or after every
    command. The setting `log_level` (`KARTOGRAF_LOG_LEVEL`) chooses what the log shows. A switch has `--no-x`.
  - A flag of one value given twice is an error; the last one no longer replaces the first.
  - `details.reason` of a wrong call says which mistake it is (`unknown_command`, `unknown_option`, `missing_option`,
    `repeated_option`, `wrong_type`, `out_of_range`, `not_allowed`, `exclusive_options`) where it was `usage` or
    `invalid_input`, and `details.flag` names the flag.
  - A file given to a call that does not exist is `not_found` (exit code 3), no longer `validation_error` or
    `internal_error`. In Python it is a `NotFoundError`, which `except ValidationError` does not catch.
    `store sidecar` still reads the sidecar of a data file that is gone.
  - `--version` after a command prints the version of the program. With a value it is `unknown_option`, but for
    `hydro download` and `sea download`, where it is the old name of `--release`.
  - `--json` prints one line. Progress is `[3/12] <unit>` on stderr. `--check` writes no file; `--plan` reads what
    `--check --json` printed.
  - `cache clear` asks at a terminal and needs `--yes` elsewhere; `cache clear --check` says what the cache holds.
  - Polish output has its letters, in UTF-8. `kartograf` alone prints the help and ends with 0.
  - `kartograf mcp` starts the MCP server; `kartograf-mcp` stays.
  - **The form of `credentials` in `config show --json` changed, without a time for the old one.** It is a list of rows
    with a `name`; it was an object by name (a text for each credential to 0.14, an object in 0.15). `Config.credentials` in Python
    is a tuple. Look a credential up by its `name`.
- `--whole-country` of a product without a national file (`boundaries --product geomorphology`,
  `geodesy --product control`, `landcover --product bdoo` and `corine`) is `unsupported` (exit code 15);
  it was `validation_error` (2).
- The copies of Nogat's schemas (`command-list-1`, `commands-1`, `result-1`, `server-1`), error
  registry, `nogat_interface.py`, `nogat_cli.py` and `nogat_logging.py` are those of standard 1.13 (Nogat
  `6edf297`, DEV-15.6); `schemas/nogat/README.md` is generated by Nogat's `sync` and lists each with its
  SHA-256. The output schema of the MCP tools allows the optional `computation_version`, the
  meanings of the codes `forbidden` and `unauthorized` name the reasons of a server behind a front,
  and a log record written with `exc_info=False` is no longer lost. No document changes.
- The code between two releases carries the development version `0.16.0.dev0` (Nogat REL-1.1); it
  called itself 0.15.4, a release it is not. Its `script generate`
  pins the commit it was installed from and runs the line with `uvx` alone; only a build whose commit is
  not known, such as a checkout, still refuses (`development_version`).

### Removed

- **BREAKING: Kartograf has no web page any more ([ADR-070](decisions/0070-the-gui-leaves-kartograf.md)).** `gui serve`,
  `serve_gui`, `GuiServed` (`kartograf-gui/1`), the page's files and the settings only it read (`basemaps`,
  `basemap_mirrors`, `basemap_extra`, `[nogat.operator]`) are gone. The page is now part of Latarnik, the front of a
  deployment, which asks `kartograf server` ([USAGE 1.16](USAGE.md#116-the-page-plans-and-scripts-in-a-browser)). The other
  commands, the library, the MCP server and the routes of `kartograf server` stay.
  - **On your own computer** see a plan with `--check` and write a script with `script generate`. If you need the page there,
    stay with 0.15.
  - **A public page** served by `gui serve` works on with the version it has. Put Latarnik in its place first, then upgrade.
- **BREAKING: the extra `gui`.** Install `kartograf[server]` for `kartograf server`.
- **BREAKING: the daily totals of `kartograf server`.** It writes no `<data_dir>/kartograf/stats.jsonl`: the front counts the
  use. A file written before stays, and nothing of Kartograf reads it: Latarnik imports it.
- **BREAKING: `[nogat.gui]` no longer names hosts of `kartograf server`.** A server without a file of its clients' keys that is
  called by such a name needs it in `KARTOGRAF_ALLOWED_HOSTS`. `gui` and `terms` are gone from the description of
  `nogat-server/1` in its OpenAPI document.

### Fixed

- A LAZ year, or a range of years, that GUGiK's service does not have (`--product laz --year 2001`) is `no_data`,
  reason `year_out_of_range`, as for the NMT: exit code 11 for a download and 14 for `--check`. It was
  `source_unavailable`, exit code 5, as if the service were down. In Python a `YearRangeError`, still a `DownloadError`.
- `store overview` and `store list` of a store that does not exist answer `not_found`, reason `path_missing`, exit
  code 3, with what to check; it was `io_error`, exit code 9, with the system's text. In Python `NotFoundError`, no
  longer an `OSError`; a root that exists and cannot be read stays `io_error`.
- `kartograf --help` names `kartograf server` and `kartograf mcp`.
- The error of an area over 100 files or 10 GB names `--check --json > plan.json`; it advised `--check --plan FILE`,
  which is deprecated. The help of `--lang` says what stays English (the JSON documents).
- [USAGE](USAGE.md), tried command by command: Data50 has 70 layers, a year without data ends a download with exit
  code 11 and `--check` with 14, `NOGAT_LOG_LEVEL` is read, and the reasons, counts and
  option names of the documents, the MCP server and `kartograf server` are those of today.
- The sidecar of an ASC file with `dx` and `dy` in its header names its NoData value; it said `null`.
- **A geometry file whose coordinates do not fit its coordinate system is refused**, such as a GeoJSON in metres without a
  `crs` member. `soil download --check` planned a file `inf_inf_inf_inf.tif`, and `landcover download` ended with an internal
  error.
- `landcover download --product bdot10k --teryt 9999` is refused before any request, as `--product bdoo` did: no voivodeship
  has that code. `--check` planned the file and ended with 0. For a county that is not stored `--check` now also asks GUGiK
  whether its package exists (one `HEAD`): a code such as 0299 ends with `no_data`, exit code 14.
- `hsg_from_rasters` refuses a `crs` that is not a projected one in metres: `pixel_m=250` in EPSG:4326 gave one empty cell of
  250 degrees.
- `--scale` with a Czech sheet or area is refused, as `--sheet-system` is; it was ignored.
- A point of a GeoPackage with an invalid byte order is refused; it gave coordinates of nothing.
- The helper process that holds the CLMS account starts on a Mac that takes long to look up its own name; it did not, and
  CORINE came as the WMS preview. When it cannot start, the warning `corine_preview` or the error says why.
- **A geometry file whose datum PROJ cannot transform is refused (`unsupported`, `transform_unavailable`).** Its area was
  placed without the datum shift, up to hundreds of metres away, without a word. A system without a named datum on the
  ellipsoid of ETRS89 or WGS 84 works as before.
- **A geometry file in S-JTSK (EPSG:5514 and its relatives) goes by the Czech operation everywhere, as a `--bbox` does.** Far
  from Czechia PROJ chose another one or none: the area lay up to about 200 m away. In Czechia and at its border nothing
  changes. The `computation_version` of `soil hsg` is 4, because its result for such a file changes; a stored HSG raster of
  version 3 is computed again at the next request.
- **A SoilGrids raster with some cells of 0 says that they are areas without data**, not a measurement: the warning
  `some_nodata` and `extra.zero_pixels` of the sidecar. Only a raster of nothing but zeros was reported. In `cfvo` 0 is a value.
- **`--force` and `--upgrade` replace a stored file that was damaged without a change of its size.** The file fetched again
  was compared with the sha256 of the sidecar, not with the stored file, so the run said `unchanged` and kept the damaged one,
  also in 0.15.2. `--upgrade` finds it only when it fetches the file; a download without these options and `--check` still
  compare the size alone.
- The command that installs a missing extra (`mcp`, `server`, …) is right in a development version too: it
  names the commit that is installed, or `uv sync --all-extras` in a checkout; it named the
  tag of a release that did not exist.
- `store list` without `--segment` or `--limit` names the missing options (`missing_option`); it
  said that `limit` must be an integer, got `None`.
- `sheet parse` of a PL-2000 code names the zone once and gives the native CRS above the parts of
  the code, not among them.
- A hint about sheets without data that holds for several of them is one line with their number
  (`arkuszy: 4`), also when only the sheet code in it differs; an area printed up to five such
  lines. `DownloadResult.no_coverage_hints` keeps all.

## [0.15.4] - 2026-12-25

A patch for Polish cutouts of heights. A cutout called 1 m could hold GUGiK's 5 m terrain, and cells of 0 m in the middle of
high ground, and nothing said so.

**Who should look at stored cutouts:** those who downloaded **NMT or NMPT of Poland with `--cutout`** (or `download_pl_cutout`), with any
earlier release. Sheets, Czech cutouts, images and LAZ are not touched.

- **What came out wrong:** GUGiK's cutout service gives the newest edition of a place. Where that is the 5 m one, it repeats each
  value on 5 x 5 cells, and Kartograf wrote the file as 1 m. By GUGiK's index the newest edition was the 5 m one in 12 of 24 places
  drawn over the country on 2026-12-25, and in all 17 that the service answered for it gave what the index says. Where two editions
  meet, the service leaves a strip of cells at 0 m, for example between ground at 262 m; a flow or flood model sees a trench there.
- **How to find the files:** this command reads the cutouts of a store, or of a directory given with `--output-dir`, and names those to
  replace. It changes nothing.

  ```bash
  uvx --from "kartograf @ git+https://github.com/Daldek/Kartograf.git@v0.15.4" python - DIR <<'END'
  import shutil, sys, tempfile
  from pathlib import Path
  from kartograf.transport.mosaic import coarse_share, void_gaps
  root = Path(sys.argv[1])
  files = sorted(root.glob("nm*/pl_1992_1m_*/bbox/*.tif")) or sorted(root.glob("*.tif"))
  for path in files:
      with tempfile.TemporaryDirectory() as scratch:
          gaps = void_gaps(Path(shutil.copy(path, scratch)), -9999.0)
      share = coarse_share(path, -9999.0)
      if share >= 0.01 or gaps:
          print(f"{path}: {share:.0%} repeats 5 m, {gaps} cells of 0 m in a gap")
  print(f"{len(files)} cutouts read")
  END
  ```

  It cannot tell a cutout in EPSG:5514 or EPSG:3045, whose cells were computed anew: download those again with `--force`.
- **What to do:** run the same download with `--force`. It writes the file, with the gaps as nodata, or it is refused with the command that
  downloads the newest 1 m sheets instead. The old version stays in the store; what was computed from it should be computed again.

### Changed

- **`elevation download --cutout` of Poland is refused where GUGiK's newest edition is the 5 m one**: a failed unit, `data_error` with the reason
  `resolution_mismatch`, nothing written ([ADR-035](DECISIONS.md#adr-035-pl-cutouts-from-gugik-wcs-with-a-prg-land-mask) erratum 4). The service offers no edition to choose, and a file of
  5 m heights under the name of 1 m is what the fault was. The message has the command for the 1 m sheets; `elevation availability` shows such
  places beforehand. `download_bbox` of NMT and NMPT does the same.

### Fixed

- **Cells of 0 m between ground over 10 m are nodata**, counted by the notice `cutout_gap_zeros`, in `gap_pixels` of the result and in the sidecar. A
  height of 0 m beside lower ground stays: Żuławy has such heights.
- The sidecar of a cutout says which grid its heights have (`extra.grid`).

## [0.15.3] - 2026-12-25

A patch for two faults. Every earlier release with the Polish orthophoto did not see the newest flights before 2024 where many
of them overlap, and took an older one, or none, without saying so. In 0.15.1 and 0.15.2 two downloads repairing one damaged
file at the same moment could stop each other; the next download names a version that stayed damaged (`broken_version`).

**Who should download again:** those who downloaded **sheets of the Polish orthophoto** (`imagery download --product orto`,
`--sheet`, or an area without `--cutout`), above all PL-2000 sheets of cities.

- **What came out wrong:** an older flight as the newest one (`6.177.11.10` in Poznań: 2017, GUGiK has 2023), "no orthophoto" for a
  sheet that has one, or "no data" for a year that exists (`--year 2023`). `--check` called such a file current, and
  `--all-campaigns` left the missing flights out.
- **Where:** in a check of 2026-12-25 the PL-1992 sheets had lost an RGB flight in 26 of 88 places in 22 cities and in 6 of 226
  places over the country, all of them of 2021 to 2023. Each of these had a flight since 2024 as well, so a download without a year
  took the right one. The older file came for PL-2000 sheets without a flight since 2024.
- **Not touched:** cutouts (`--cutout`), the Czech orthophoto, true and oblique orthophotos, intensity images, NMT, NMPT and LAZ.
  A stored file is what its name and sidecar say; only a newer one may exist.
- **How to find the files:** this command (Linux, macOS, with this version) asks GUGiK about each stored sheet that came from the
  layer of older years. `newer` (`nowsza`) names a sheet to download again; a file you chose with `--year` is listed too.

  ```bash
  grep -rl --include='*.meta.json' SkorowidzeOrtofotomapyStarsze DIR/orto | xargs -n 1 basename -s .tif.meta.json | sort -u | xargs -I {} kartograf imagery download --product orto --sheet {} --root DIR --check
  ```

- **What to do:** run the same download again with `--upgrade`; the old version stays in the store. Plain files (`--output-dir`)
  have no sidecar: download them again. After "no orthophoto" or "no data" run the same command again.

### Fixed

- **`imagery download --product orto` finds every flight of a sheet of the Polish orthophoto
  ([ADR-041](DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report)
  erratum 6).** GUGiK's WMS index gives at most 20 records of a point and leaves out the newest years before 2024. The sheets
  now come from its WFS index, as those of NMT and NMPT, in one request instead of four.
- Two downloads that repair the same damaged file at one moment (two processes on one store, with `--upgrade` or `--force`)
  no longer stop each other: with 0.15.1 and 0.15.2 one of them could end with "failed to save the version". The file is now
  replaced in one step.

## [0.15.2] - 2026-12-25

A patch for two faults that the earlier releases have too: an area in PL-2000 sheets was downloaded without the sheets near
the western border of a zone, and two downloads of one file at the same moment could take a good version for a damaged one.

**Who should download again:** those who downloaded an **area** (`--bbox`, `--geometry`) in PL-2000 sheets
(`--sheet-system 2000`), or a sheet typed without the zero (`--sheet 6.181.9.05`), with 0.7.0 to 0.15.1 near the western
border of a zone.

- **Where:** eastings below 412 000 in a zone, that is below 6 412 000 (zone 6), 7 412 000 (zone 7) and 8 412 000
  (zone 8): the strips west of about 16.7, 19.7 and 22.7 degrees E up to the border of the zone, at most about 43 km wide.
  In zone 5 this strip lies outside Poland.
- **What:** sheets of NMT, NMPT and the orthophoto. Not LAZ, not a cutout (`--cutout`) and not PL-1992 sheets.
- **How to tell:** the run warned "GUGiK has no data for ... sheets" and named codes whose third part has one digit, such as
  `6.181.9.05` (`summary.no_coverage` of `--json`), or it ended with exit code 14. The other sheets of the area are right.
- **What to do:** run the same command again; with `--check` it lists the sheets that are missing as "to download". Not every
  place has PL-2000 sheets: a sheet that this version does not find either is not at GUGiK.

### Fixed

- **The PL-2000 sheets of the columns 1 to 9 of a zone are found by an area.** GUGiK writes the column with two digits
  (`6.181.09.05`); Kartograf computed `6.181.9.05`, did not find it in the index and said that there is no data, "e.g. sea,
  area abroad". Only a code typed with the zero worked. Now both forms are one sheet, and the code, the path and the file name
  have two digits; files stored before keep their place. A program that compares codes as text now gets the longer form.
- Two downloads of the same new file at one moment (two processes on one store) no longer take the version that the
  other has just published for a damaged one. 0.15.1 deleted its sidecar and wrote it again; the data was not touched.

## [0.15.1] - 2026-12-25

A patch for two faults that the earlier releases have too: a damaged file of the store was reported as good, and
Data50 of an area could not be downloaded.

**After the upgrade:** a download may end with `broken_version` where it succeeded before. The named file was damaged
already: restore its directory, or run the command with `--force`.

### Fixed

- `landcover download --product data50` of an area works again. Between October and December 2026 CUZK replaced layer 65
  of the service (`zahrada_sad_park_vinice_chmelnice`) by two, and every request failed with "Layer not found", also in
  the earlier releases. The file has 70 layers now: `vinice_chmelnice_ovocny_sad_ostatni` and
  `zahrada_park_okrana_zahrada_udrzovana_zelen` in place of the old one. A file stored before keeps the old layer until
  `--force`. The national file (`--whole-country`) was not affected.
- **A stored file of another size than its sidecar says, such as one cut short by a full disk, is no longer reported as
  good.** `download` ended with success, also with `--upgrade` and `--force`, and left the damaged file in the store; so did
  the earlier releases. Now a download without these options ends with `data_error` (`broken_version`, `BrokenVersionError` in
  the library) before any request and names the directory; `--check` says the same, for one of several files as `check_failed`. `--force` and
  `--upgrade` fetch the file and write the version again. The bytes are not compared, only the size.
- `--force` and `--upgrade` also write a sidecar again that cannot be read; they reported success and left it.

## [0.15.0] - 2026-12-25

A minor release: the server can stand behind a front, and the soil groups change. Breaking changes:

- **Loam, silt loam and silt are soil group C; they were B.** Curve numbers and runoff computed
  from new soil group rasters are higher where these soils lie. A stored raster is computed again.
- The account of the CLMS comes from a key file. The variable `CLMS_CREDENTIALS`, which held
  the account itself, is refused.
- `kartograf server` and `kartograf gui serve` answer only under the names they know: put a
  public name, a container's name or an address into `KARTOGRAF_ALLOWED_HOSTS`.
- In `config show --json` each credential is an object; read its `state`.

Known limits:

- `landcover download --product data50` for an area ends with exit code 11, because ČÚZK replaced
  layer 65 of Data50 by layers 69 and 70. Earlier releases have this too. The file of the
  whole country works.
- On macOS the CLMS Auth Proxy, which CORINE as GeoTIFF needs, may fail to start
  (`Proxy did not output port number`). Linux is not affected.

### Added

- **`kartograf.testing` is a public module (Nogat AGI-7.1, ECO-126).** `interface/library.json`
  lists it with its names and signatures beside `kartograf.__all__`; `import kartograf` does not
  load it. Every other submodule is private and may change without notice.
- Names in `kartograf.__all__` that consumers imported from private modules, which still
  hold them: `SkorowidzRecord` (`kartograf.providers.pl.skorowidz`), the record that
  `resolve_campaigns` returns and `download_record` takes; `query_skorowidz_layer`,
  `record_year`, `resolution_label`, `sheet_frame_2180` and `overlaps_area`, for a reading of the
  GUGiK sheet index of one's own; `SessionPerThread` (`kartograf.transport.http`);
  `GugikImageProvider`, the provider of every GUGiK image product. `Parser2000.SCALE_HIERARCHY`
  lists the scales of PL-2000, as `SheetParser.SCALE_HIERARCHY` those of PL-1992
  ([USAGE 2](USAGE.md#2-python-library)).
- **Bounds of one call of `kartograf server`, with settings
  ([USAGE 8.8](USAGE.md#88-http-server-kartograf-server)).** `search_max_sheets` (25000): the sheets of one
  `sheet find`, of the `descendants` of `sheet parse` and of an availability report;
  `plan_max_requests` (2500): the requests of one plan or availability report to the sources. A plan
  whose area has more than twice `plan_max_units` sheets is refused before its first request.
- **`allowed_hosts`: the names `kartograf server` and `kartograf gui serve` answer to.** They answer
  at `localhost`, the loopback addresses, the address of `--host`, the hosts of `[nogat.gui]` and
  those of `KARTOGRAF_ALLOWED_HOSTS`; at another name `403 forbidden` (`invalid_host`), but for
  `/health`. **Before the upgrade:** a server reached under a name or an address that these do not
  give, such as a container's name or the address behind `--host 0.0.0.0`, needs it in
  `KARTOGRAF_ALLOWED_HOSTS`.
- **The keys of the clients of `kartograf server`, for a front such as Latarnik (Nogat AGI-6.13,
  [USAGE 8.8](USAGE.md#88-http-server-kartograf-server)).** With the file `keys/kartograf-front.key`
  of nogat's configuration directory, or the one `KARTOGRAF_FRONT_KEY_FILE` names, every request but
  `/health` needs `Authorization: Bearer <key>` (`401 unauthorized`, `front_key_missing`,
  `front_key_invalid`). A client may have two keys during a change; each key has the request, plan
  and call limits for itself, and no address is read. The run of a data command answers a client
  with a key `403`, `public_read_only`. Without the file the server asks for no key, as before.
- The settings `port` (8065), the port of `kartograf server` without `--port`, and `client_calls`
  (2), the calls of one client that use the network or search sheets at a time.
- `config show` lists `KARTOGRAF_FRONT_KEY` beside `CLMS_CREDENTIALS`, and the OpenAPI document
  names the clients' key (`ClientKey`, HTTP `bearer`, optional) and `401`, `403` and `429` of every
  operation.

### Changed

- **BREAKING for the results: loam, silt loam and silt are hydrologic soil group C; they were B**
  ([ADR-025](DECISIONS.md#adr-025-texture---hsg-mapping-and-the-canonical-usda-triangle-070-audit)
  erratum 3). `soil hsg`, `calculate_hsg` and `hsg_from_rasters` take version 2 of Hydrolog's table
  `texture_hsg`, the groups of NEH 630 ch. 7 for a deep soil; its
  [ADR-0088](https://github.com/Daldek/Hydrolog/blob/develop/docs/decisions/0088-loam-silt-loam-and-silt-are-soil-group-c.md)
  has the sources and the case against. No other class moves. About 22 % of Poland goes from B to C with
  `--depth-rule least-permeable` (loam 13.6 %, silt loam 8.0 %), 25 % with `--depth 0-5cm`: the Carpathians,
  the loess and some of the lowland tills. Curve numbers from these groups rise, for example 63.5 to 73.7 in one flysch
  catchment; sandy loams keep theirs. **After the upgrade** run `soil hsg` again for every area (it
  reads the stored inputs and makes a new version) and compute the curve numbers again; do not mix the
  two in one study. The descriptions of the groups in `--summary` name the textures anew.
- **`hsg_statistics` (`soil hsg --summary`) gives true areas on the ellipsoid of the raster's CRS
  in every projection
  ([ADR-068](decisions/0068-true-areas-of-the-soil-groups.md)).** The areas of a projected raster
  were those of its plane: 0.06 to 0.08 % off in EPSG:2180, 2.5 times too large in EPSG:3857. The
  areas of a SoilGrids raster (EPSG:4326) stay as they were. They agree with Hydrolog's
  `soil hsg-stats`. A raster without a CRS of the Earth, or beyond the domain of its projection, is
  a `NoTrueAreaError` (`data_error`, reason `no_true_area`); one without a CRS had plane areas.
- **A stored HSG raster is reused only when the same computation made it
  ([ADR-069](decisions/0069-a-stored-derived-raster-names-its-computation.md)).** The match compared
  the inputs alone, so the rasters of 0.7.0 to 0.8.1 kept the class limits corrected in 0.8.2, also
  with `--force`. The sidecar and the GeoTIFF now name the `computation_version`. **After the
  upgrade** the first `soil hsg` of every area computes its raster again, once, from the local
  inputs, as a new version, and the new `info` notice `older_computation` names the old one, also in
  `--check`.
- **The texture table of the soil groups is Hydrolog's `texture_hsg`, version 2**, kept as a data
  file and compared by a test with a frozen copy of Hydrolog's. Its version is in the sidecar of an
  HSG raster (`extra.texture_table`, `texture_hsg/2`) and in the match that reuses a stored one, so a
  new version of the table computes the rasters again.
- The sidecar of a file whose heights Kartograf converted (Czech cutouts, sheets and tiles) has
  `vertical_source` `converted`, no longer `native`.
- `soil hsg` publishes its `computation_version`, 3, in `commands list`, `commands schema` and the
  result envelope (Nogat CMP-2.9).
- **`kartograf server` and `kartograf gui serve` take Tuga's layer
  ([ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md), amendment 2), the code every
  server of the ecosystem shares; Kartograf now depends on `tuga`.** For a client:
  - `api` of `nogat-server/1` is `{"1": "../v1"}`, relative to the document, no longer `/api/v1`:
    resolve it against the document's address. `gui`, without an address in `[nogat.gui]`, is
    `../../`.
  - `request_limit` counts every request but `/health` (of the GUI its API and HTML pages, as
    before), and both limits hold for any window of their length, not for one that starts with the
    first request. `details` of `429` with `request_limit` has `retry_after_s` alone.
  - A write is also refused as `cross_site` for an `Origin` that is no host of the server.
  - A path with a control character is `404`, and `GET /api/v1/server` counts no visitor.
  - `trusted_proxies` takes `unix`, and no address with host bits after its network's
    (`192.0.2.5/24`).
- **The CLMS credentials, for CORINE as GeoTIFF, come from a key file (Nogat DEV-13.1,
  [USAGE 6](USAGE.md#6-clms-api-configuration-corine-geotiff)):** first
  `keys/kartograf-clms-credentials.key` of nogat's configuration directory, then the file
  `CLMS_CREDENTIALS_FILE` names, on macOS else the Keychain as before. **Before the upgrade:** put the
  JSON of `CLMS_CREDENTIALS` in one of the two files, mode `0600`, and unset the variable. While it is
  set, a CORINE request of a year with CLMS data and `config show` stop (`validation_error`,
  `credential_in_environment`). The Kartograf script of a CORINE line checks the same places.
- A plan of `kartograf server` uses no CLMS credentials of its machine: CORINE is planned as the WMS
  preview there.
- The CLMS Auth Proxy keeps the logs of a Nogat server in `<state_dir>/kartograf/logs`, without the
  client's address, which its request lines on stderr had.
- `kartograf gui serve` warns at its start of a key file of the server's clients
  (`keys/kartograf-front.key`): a browser sends no such key, so every visitor gets `401`.
- **`credentials` of `config show --json` gives an object for each credential**, `{state, files,
  source, hidden}` (Nogat DEV-18.6), where it gave `present` or `missing`: read `state`.
- `kartograf server`: a `POST` with a body needs `Content-Type: application/json` (400,
  `content_type`), and one that a page of another site sends is `403 forbidden` (`cross_site`).
- `kartograf server`: `elevation availability` counts by `plan_limit`, and its `force` is refused
  (403, `force_option`); the answers come through the server's index cache.
- `kartograf server`: a client of the limits is an IPv4 address or the /64 network of an IPv6 one. Of
  one client two calls that use the network or search sheets run at a time; its further ones wait.
- The copies of Nogat's schemas (`command-list-1`, `commands-1`, `result-1`, `server-1`), error
  registry, `nogat_interface.py` and `nogat_logging.py` are those of standard 1.12 (Nogat `4b96261`,
  DEV-15.6); `schemas/nogat/README.md` is generated by Nogat's `sync` and lists each with its
  SHA-256. The output schema of the MCP tools allows the optional `computation_version`, the
  meanings of the codes `forbidden` and `unauthorized` name the reasons of a server behind a front,
  and a log record written with `exc_info=False` is no longer lost. No document changes.
- The examples of the catalog, the OpenAPI document, the MCP server and the guide for agents name
  stores under `/srv/data` (DOC-1.9).
- Install commands are exact (Nogat REL-5.1): the hint of `missing_dependency` gives the Git address
  with the release tag of the running version,
  `uv add "kartograf[mcp] @ git+https://github.com/Daldek/Kartograf.git@v<version>"`, and
  `AGENTS.md` and `llms.txt` ask for a release tag instead of the default branch.
  `tests/contract/test_install_commands.py` reads every install command and compares the tag of
  both documents with the version.
- The CLMS Auth Proxy prints a key of its start after its port and asks it of every `POST`
  (`X-Kartograf-Proxy-Key`); `AuthProxyClient` sends it.

### Fixed

- A directory in a store of Koga (`koga-store.json`) is refused as an output directory and as a
  store root, like one in a store of Obserwator (Nogat DEV-19.12).
- The box of a CORINE request to CLMS has the order of the portal's own client, longitude first; it
  had latitude first, which neither the client nor the server uses (not run live: it needs an
  account).
- An NMT or NMPT sheet whose file has no height at all is no longer a full sheet when GUGiK's index
  says so (border sheets): no `full_sheet/` link, `extra.campaign.full_sheet` `false`,
  `extra.coverage` `0.0` and the `warning` `all_nodata`. A later run keeps it so: a `full_sheet/`
  link to an older flight with heights stays there. Sheets stored before keep their sidecars.
- `landcover download --product bdot10k --layers BUIB` takes GUGiK's misspelt table `OT_BIUB_L`
  too; it was left out without a word. A package stored before keeps the gap, also with
  `--upgrade`: download it again with `--force`. The powiat 2472 is known to have that table.
- The documentation and the catalog give the cell of a SoilGrids file, about 155 x 266 m in
  EPSG:4326; they gave the 250 m of ISRIC's own grid.
- `kartograf server`: a whole number of thousands of digits in the query and a body nested too deep
  are `400 validation_error`, not `500`; a body that does not arrive within 60 s is given up.
- An answer of a source is read into memory up to 512 MB as it decodes (128 MB in a call of the
  server) and is `source_unavailable` past it; files are streamed to disk as before.
- The CLMS Auth Proxy judges the host of an address as the request is sent, and takes no address
  with a user name or a backslash.
- The guide for agents says where `country` is required with a bbox or geometry: in the commands that
  have the option (`elevation download`); `landcover download` refuses it. The Polish help of
  `sheet find --bbox-crs` gives its default, EPSG:2180, instead of „wymagany”, and the description of
  `soil hsg --summary` says that the shares of A-D are of the area with data and the share of
  `nodata` of the whole area.
- `scripts/generate_interface.py` writes the same `interface/config.json` on Windows as elsewhere.

### Documentation

- [USAGE 1.16](USAGE.md#116-the-gui-plans-and-scripts-in-a-browser-gui-serve) shows how to select
  an area in the browser, check the plan, and save and check a download script, with screenshots.
- [USAGE 7](USAGE.md#7-known-issues-and-limitations): about 20 % of the NMT 5 m sheets declared in
  PL-EVRF2007-NH seem to hold PL-KRON86-NH heights, 0.14 to 0.18 m lower; what it means and how to
  check one sheet. SCOPE and the catalog (`vertical_crs`) say that the vertical CRS of a sheet is the
  declared one, which Kartograf does not verify. No height and no label changes.

## [0.14.1] - 2026-12-24

A patch for those who open Kartograf's page (`kartograf gui serve`) on Windows. The other
commands, the library, the MCP server and `kartograf server` are as in 0.14.0.

**After the upgrade:** start `kartograf gui serve` again. If the page is still empty, reload it
without the browser's cache (Ctrl+F5). Nothing in the store or the settings changes.

### Fixed

- **`kartograf gui serve` on Windows: the page no longer stays empty.** On some Windows
  installations the registry names no script type for `.mjs`, or a wrong one; the map's module then
  came as `text/plain` and the browser refused it. This is so in every version with the page,
  0.10.0 to 0.14.0. The page's scripts and styles are now always `text/javascript` and `text/css`,
  whatever the registry says.

## [0.14.0] - 2026-12-23

### Added

- `interface/`, the snapshot of Kartograf's public interfaces in Nogat's format
  `nogat-interface/1` (AGI-4.5), which Nogat's conformance checker reads: the catalog
  (every command of `commands schema --command`), the command lines of `kartograf`
  (with `server`) and `kartograf-mcp`, the MCP tools, the OpenAPI document, the routes
  of `kartograf server` and `kartograf gui serve`, the signatures of `__all__`, the
  defaults of `config show` and the error codes. `uv run scripts/generate_interface.py`
  writes it with `scripts/nogat_interface.py`, a byte-for-byte copy of Nogat's
  reference module; `tests/contract/test_interface_snapshot.py` fails while it is stale.

## [0.13.0] - 2026-12-18

### Added

- **`kartograf server` and `kartograf gui serve` answer `GET` and `HEAD` `/health` for an uptime
  monitor (Nogat AGI-6.11, standard 1.11).** `200` with
  `{"status": "ok", "app": "kartograf", "version": "<version>"}`, `Cache-Control: no-store`,
  without authentication; it reads neither the metadata cache nor anything else and asks no
  source. It is not under `/api/`, so the request limit and the daily totals of `stats.jsonl`
  (neither a visitor nor a page view) do not count it; the access log records it as any request.
  `GET /api/v1/server` stays the discovery document, the OpenAPI document does not list
  `/health`, and no other path answers otherwise ([USAGE 8.8](USAGE.md#88-http-server-kartograf-server)).
- **`kartograf server` and `kartograf gui serve` show the OpenAPI document in Nogat's API page at
  `/api/v1/docs/` (Nogat AGI-6.12, standard 1.11).** `GET` and `HEAD` `/api/v1/docs/` answer
  the kit's `nogat-api-docs.html` (`text/html; charset=utf-8`), and
  `/api/v1/docs/nogat-api-docs.js` and `.css` its two files (`text/javascript`, `text/css`),
  which draw `../openapi.json`; `/api/v1/docs` answers `308` with `Location: docs/`. The three
  files are kit 1.6.0's, copied byte for byte into the server package, `server/nogat/`
  (DEV-15.6; the GUI's copy of kit 1.4.2 stays as it is), read once and answered from memory
  with `Cache-Control: no-cache`, an `ETag` (`304` to a matching `If-None-Match`) and a
  Content-Security-Policy that names no other origin, without authentication; the OpenAPI
  document does not list them; `kartograf server --help` names the page and `/health`. Under
  `gui serve` the page comes before the GUI's files and keeps its own Content-Security-Policy,
  the GUI's other security headers added; an answer that carries one of the GUI's headers itself
  keeps its own. Every address is relative, so the page reads right under a mount prefix and
  behind Latarnik ([USAGE 8.8](USAGE.md#88-http-server-kartograf-server)).

### Changed

- The working documents (progress note, plans, specs, research reports) are kept outside the
  repository and the documentation is neutral (Nogat ECO-116, DOC-1.9): `docs/PROGRESS.md`,
  `docs/plans/`, `docs/research/` and `docs/superpowers/` leave git, and the documentation, ADRs,
  comments and tests no longer refer to them, quote people or name private infrastructure; the
  message of an invalid `trusted_proxies` gives `192.0.2.0/24` as its example network;
  `schemas/nogat/server-1.schema.json` is copied again from Nogat `0eb8fef` (standard 1.10),
  whose description no longer refers to plans, and validates the same documents.
- Documentation: `README.md` is a short page (what Kartograf is, installation from the tag
  `v0.12.0`, first use, links), its details in [`docs/USAGE.md`](USAGE.md) (decision of
  2026-12-13, a deviation from DOC-2.1, listed in `CLAUDE.md`); the guide for agents (`AGENTS.md`,
  `llms.txt`, the `agents-md-block`) names the state territories of EE, FI, LT, LV and SK and asks
  for the resolution and the vertical CRS only where the source needs them, and for a unit or
  country file where the command offers one. `tests/contract/test_readme.py` keeps the budget,
  checks the links and runs the README's command lines; the check of the settings table moved to
  [`docs/USAGE.md` 9](USAGE.md#9-settings-and-directories) (`tests/contract/test_docs_tables.py`).

### Fixed

- Tests: the browser test of a sheet picked on the map waits until that sheet is rendered under the
  point it clicks, not only until some sheet of the view is: the sheets' tiles load one by one, and a
  click on a tile not loaded yet picked nothing.

## [0.12.0] - 2026-12-11

A minor release, the member of Nogat `v0.8.0` (the release round after `candidate-21`): the
group `sea` of EMODnet's bathymetry and coastline ([ADR-067](decisions/0067-emodnet-bathymetry-and-coastline-of-the-european-seas.md)) and the state
territories of Estonia, Finland, Lithuania, Latvia and Slovakia ([ADR-066](decisions/0066-state-territories-of-national-registers.md)).

### Added

- The state territories of Estonia, Finland, Lithuania, Latvia and Slovakia from their national
  registers ([ADR-066](decisions/0066-state-territories-of-national-registers.md)):
  `boundaries download --product admin --whole-country --country ee|fi|lt|lv|sk` stores each
  register's file as published, its sidecar naming the register (`dataset`, `provider`), the URL
  (`extra.source.url`), the licence and the day: `ee.maru.ehak` (Maa- ja Ruumiamet, EHAK
  municipalities to the sea border, SHP, EPSG:3301), `fi.mml.inspire_au` (Maanmittauslaitos, the
  INSPIRE state unit as one WFS GetFeature, GML, EPSG:3067), `lt.rc.address_register` (Registru
  centras, the 10 counties, GeoJSON, EPSG:3346), `lv.vzd.address_register` (VZD, the spatial data
  of the state address register, SHP, EPSG:10306) and `sk.gku.inspire_au` (GKU, INSPIRE
  administrative units, GeoPackage, EPSG:4258). These countries take `--whole-country` only: no
  area, never part of `--country auto` or of a value per country. Sweden (Lantmäteriet) and
  Denmark (DAGI) need an account and come later.
- The unit package file kinds `gml` (one complete WFS 2.0 answer: `numberReturned` equal to
  `numberMatched` and not 0) and `geojson` (a GeoJSON feature collection), stored as published.
- The group `sea`: EMODnet's bathymetry and coastline of the European seas ([ADR-067](decisions/0067-emodnet-bathymetry-and-coastline-of-the-european-seas.md); EMODnet
  only, no national depth data). `sea download --product bathymetry`
  with `--bbox` or `--geometry` writes one NetCDF-3 cutout of the DTM 2024 grid from EMODnet's ERDDAP
  (`bathymetry_dtm_2024`, every layer, LAT, the cells the area overlaps; within 36 W-43 E, 15 N-90 N and at
  most 10,000,000 cells, else an error naming the tiles), and with `--tile A1`..`H8` the published tile ZIP as
  is (LAT `--format NETCDF|TIFF|ASC`, MSL `ASC`); `--product coastline --region europe --vertical-crs
  LAT|MSL|HAT` reads the shapefile ZIP of one level out of the 2022 release's ZIP by range requests, checked
  against the length, size and CRC the registry pins (`data_error` on a difference, no whole-ZIP fallback); the
  coastline 2024 is refused with its reason (one 2.6 GB ZIP of deflated archives). `--vertical-crs` is
  required; `--version` defaults to the newest release Kartograf reads. Files go to
  `sea/eu_bathymetry_<lat|msl>_<netcdf|tiff|asc>/{bbox|tile}/...` and
  `sea/eu_coastline_<lat|msl|hat>/region/europe.zip`, labelled by the day the release was published
  (`2024-12-31`, `2023-03-15`); the sidecar names
  the vertical reference (EPSG:5861 LAT, EPSG:5714 MSL, EPSG:5872 HAT, with a note on the Baltic's BSCD2000
  sources), the release with its DOI and the two lines EMODnet asks for (the release's citation and its
  acknowledgement of data products). `download_sea`, `check_sea` in `kartograf.__all__`; the MCP tools
  `kartograf_sea_download` and `kartograf_sea_list_sources`; `TransportKind.ERDDAP` and the capability
  `region_files`. The planned basin outline is dropped.

### Changed

- `FILE_SUFFIX` moved from `kartograf.transport.unit_package` to `kartograf.sources.descriptor`,
  beside `FileKind`.
- The plans of the sea sources carry the lines of the release (`download/plan.py`), the store names the sea
  segments by their tokens (`describe_segment`, ` · LAT · NETCDF`) and takes `request.region` as a unit, and
  `command_for_file` rebuilds `sea download` for every sea file ([ADR-067](decisions/0067-emodnet-bathymetry-and-coastline-of-the-european-seas.md)).

### Fixed

- A parallel download on macOS no longer fails with `io_error` (`OSError: [Errno 22] Invalid argument`)
  when one unit fails: macOS refuses a `mkdir` with `EINVAL` while the failed unit's cleanup removes the
  empty `versions/.incoming` tree above it, and `ensure_dir` now retries that refusal as it retries the
  vanished parent and Windows' "delete pending" (Nogat candidate-21, run 48759448156:
  `test_bdoo_area_voivodeship_without_package_fails_alone` and
  `test_laz_tile_failures_are_error_with_full_list`, exit 9 instead of 10).
- Tests: the bash scripts of `script generate` are run on Windows by the bash on `PATH` (Git Bash), not by
  `System32\bash.exe`, the WSL launcher, which fails without a distribution; their output is read as UTF-8
  and the direct script's target is expected as the shell names it (`/c/...`). The MCP test of a scripted
  line quotes its geometry path, so a Windows path keeps its backslashes (CI run 48647337771).

## [0.11.0] - 2026-12-07

A minor release with a breaking change of the `file_footprint` cache: the footprints of unit files as
the boundaries of their units, for Archiwista's map ([ADR-065](decisions/0065-unit-files-are-outlined-by-their-unit.md)).

### Added

- `file_footprint` outlines a file of one TERYT unit or one KU by its unit's boundary ([ADR-065](decisions/0065-unit-files-are-outlined-by-their-unit.md)):
  `Footprint.unit` is `("teryt", <2 or 4 digits>)` or `("ku", <6 digits>)` whichever source gave
  the envelope (`None` for an SM5 sheet and every other file), and `Footprint.outline` the unit's
  boundary as a GeoJSON `Polygon` or `MultiPolygon` in EPSG:4326 (plain lists, 7 decimals,
  exterior rings counter-clockwise like `SheetOutline.outline`), simplified with a tolerance of
  10 m in the unit's CRS (EPSG:2180, EPSG:5514). The boundary comes from the caller's `cache`,
  else from the store's own whole-country package, read in place through GDAL's `/vsizip/` once
  per process (`boundaries/pl_prg_shp/country/pl.zip`: `A02_Granice_powiatow`, for a 2-digit code
  `A01_Granice_wojewodztw`; `boundaries/cz_ruian_shp/country/cz.zip`: `1/KATUZE_P`, one KU by its
  feature id), else, only with `network=True`, from the PRG WFS and RUIAN layer-7 answers that
  already gave the envelope. It is drawn only when its WGS84 envelope and the file's overlap by
  at least half of the smaller one, so a sidecar's code that does not describe the file draws
  nothing; a boundary that cannot be read, parsed or moved gives no outline, never an error. The
  envelopes, their `source` and their order are unchanged. On a test store the 112 entries
  of its 56 BDOT10k counties get their counties from the store's PRG package without network:
  3.8 s for the 112 calls against 2.6 s for the envelopes alone, a median of 1,072 points and
  25.5 kB of GeoJSON per county.
- `UnitExtent(bbox, outline=None)` in `kartograf.__all__`: the extent of a unit of a unit index,
  its envelope in the unit's CRS and its boundary (`None` for an SM5 sheet).

### Changed

- BREAKING for a caller of `file_footprint(cache=...)`: the cache maps `(kind, code)` to
  `UnitExtent` instead of `BBox` and is filled also by reads of the store's boundary packages.
  With `network=True` a unit file whose header gives its envelope may now ask the index for its
  boundary (once per unit) and raise its `DownloadError`. What to do: start a new cache (drop one
  of `BBox` values) and read `UnitExtent.bbox` where the cache gave a `BBox`.

## [0.10.1] - 2026-12-03

A patch, the member of Nogat `v0.7.1`: the social preview of the GUI's start page and the
English path of its terms.

### Added

- The GUI's start page carries the social preview tags of Nogat standard 1.7 (DEV-15.18,
  ECO-102; [ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) erratum 4), so a link to it on LinkedIn shows Kartograf's card: a
  `description`, `og:type`, `og:site_name`, `og:title`, `og:description` (English, the image's
  name and tagline) and `twitter:card` `summary_large_image`; with Kartograf's address in
  `[nogat.gui]` the server adds `og:url` (that address with the page's path and the request's
  query) and `og:image` (`nogat/og-image.png` under it, `image/png`, 1200 × 630, with its alt),
  and without it leaves both out. The image is a copy of Nogat's
  `design/social/kartograf/og-image.png` at `develop` `843f8dc`, recorded in `nogat.json`.

### Changed

- The GUI serves the regulamin of a public GUI at `terms.html` (Nogat standard 1.7: DEV-2.6,
  DEV-15.7 as amended by ECO-101; [ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) erratum 3): `site.json`'s `terms`, the rail's link, the
  app menu and the `terms.url` of the GUI's entry in `nogat-server/1` name it. Its former path
  `regulamin.html` answers `308` with the relative `Location: terms.html` for good, so old links,
  a mount prefix and a fragment keep working. The page's title and text stay „Regulamin”.
- The copies of Nogat's GUI kit 1.4.2 (`nogat-sources.js`, `nogat-sources.css`,
  `nogat-app-menu.js`, `nogat-kit.json`; `nogat.json` names Nogat `develop` `18a9f81`) and of
  `schemas/nogat/server-1.schema.json`, whose examples name `/terms.html`.

## [0.10.0] - 2026-12-01

### Added

#### `kartograf gui serve`: the page beside the server (ADR-063 decision 9)

- The catalog command `kartograf gui serve [--host 127.0.0.1] [--port 8065] [--no-browser]`
  (group `gui`, extra `gui`, no MCP tool, `rest` `null`; library `serve_gui`, document
  `kartograf-gui/1` with `url`, `started_at` and `stopped_at`) serves the page of
  `src/kartograf/gui/web/` and the read-only `/api/v1` of `kartograf server` in one process
  until Ctrl+C or `SIGTERM`, and opens the page in a browser. `kartograf.server.serving.run_app`
  is the uvicorn loop of both; `create_app` takes a `Page`: its routes after the API's, its
  headers on every answer, its HTML pages counted in the request limit, the visitors and
  the page views (a page over the limit gets a short `429` page with `Retry-After`), and
  `gui` and `terms` in its entry of `nogat-server/1`.
- The page (ES modules, no build step): Nogat's shell with Kartograf's mark, Polish and
  English, the light and the dark theme (kept in the browser as `nogat-theme`), the app menu
  of `[nogat] gui`, the regulamin of a public GUI (`[nogat.operator]`: the kit's
  `nogat-terms.html` filled at the start with the blocks `gugik`, `cuzk` and those of the base
  maps offered, at `/regulamin.html`, linked at the foot of the rail and in the app menu) and
  a map on MapLibre GL JS 6.14.0 over the shared base maps of the kit (`basemaps`,
  `basemap_mirrors`, `basemap_extra` of `nogat.toml` or `KARTOGRAF_BASEMAPS`/`NOGAT_BASEMAPS`;
  a wrong value stops the start with `validation_error`, `invalid_config`), offered in the
  kit's `<nogat-basemaps>` of the right panel, which a deployment without base maps does not
  show; a base map that does not load is marked „Podkład nie odpowiada” in the switcher and
  named over the map („Podkład mapy się nie wczytał. Wybierz inny podkład.”) until another
  is chosen, nothing switching by itself. The settings of the
  page are `site.json` beside it; the page finds its API by `GET /api/v1/server`. Every
  answer carries a Content-Security-Policy that names no remote origin but those of the base
  maps offered.
- The form, the area and the plan beside the map: Nogat's `<nogat-command-form>` of
  `elevation download` (NMT, NMPT, LAZ) or `imagery download` (the orthophoto), generated from
  `commands schema --form`, its line written by `commands format` and a pasted line read by
  `commands parse` (a line of the other command switches the form). `check`, `plan`,
  `geometry` and `layer` are not shown; each product starts with its usual choices (`pl`, the
  1992 sheets, 1 m, EVRF2007; LAZ without a resolution or a sheet system), which a person may
  change. The area is a rectangle drawn on the map (`--bbox … --bbox-crs EPSG:4326`), a 1:10 000
  sheet picked among the sheets of the view (`sheet find`) or one typed, outlined on the map.
  „Sprawdź plan” sends the options of the line (`commands format`) to
  `POST <group>/download?check=true` and shows the plan before anything is generated: its
  notices, a table of its files (the unit and the file, the size where known, the source with
  its provider and licence, the state with the reason a file has no address of its own),
  marked incomplete when it is not `ok` or holds a keyed source, the sources' lines in the
  kit's `<nogat-sources>`, and the footprints of its units on the map (a PL-1992 sheet or a
  GUGiK LAZ tile from its code, another sheet from `sheet parse`, a cutout as its area); a row
  and a footprint select each other. A server's error stands under the option it names, and an
  edit after the check marks the plan as stale. The view's right panel holds the plan and the
  base maps.
- Each notice of a JSON document carries, beside its English `message`, the optional `i18n`:
  `{"pl": "…"}`, its catalog message in Polish with the Polish letters ([ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) amendment 1).
  `message` stays English (AGI-9.2) and the field only adds to the schemas `/1`; it is in the
  domain documents and the envelope alike (`--json`, MCP results, the server's answers), and a
  notice read back from a plan file has its English text only. The page's plan shows a
  notice's `i18n` in the page's language, so the LAZ notice reads „pominięto 21 kafli LAZ …”
  on a Polish page.
- The outputs of a checked plan beside it, for bash or PowerShell: (a) the line, to copy or
  save as `kartograf.txt`; (b) the script that runs the line (`POST script/generate`, saved as
  `kartograf.sh` or `kartograf.ps1`); (c) the script that fetches the plan's files directly
  (`POST script/generate` with the checked plan and `direct`, its target the output directory),
  with the count of its files and the reasons for those left out. Each script is asked for once
  per plan and shell; the outputs are hidden while the plan is stale. Browser tests of the main
  flow (Playwright, marker `e2e`, `tests/e2e/`) run against the real server with recorded plans.
- Nogat's kit 1.3.0 (`design/kit/`), `tokens.css` and the marks copied from Nogat `1a68cc7`
  (`web/nogat/nogat.json`, `nogat-kit.json`); MapLibre GL JS 6.14.0 and the Noto Sans glyphs
  vendored with their licences (`web/vendor/vendor.json`), checked against npm and the
  openmaptiles release.

#### The fields of a command form and the route on the server (ADR-063)

- `kartograf-commands/1` writes the rules among the options as the fields a form reads (Nogat
  AGI-2.3, the kit's `<nogat-command-form>`; [ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) decision 1), derived from the declared
  `Constraint`s: each option gets `requires` and `excludes` (the options a call that gives it also
  gives, or does not give) and `applies_to` and `required_when` (where it applies and where it is
  required, `{option: true | [values]}`). Several rules of one kind on one option merge
  (`applies_to` where all of them hold, `required_when` the values of one option; another merge is
  refused when the catalog is built), a name that is no option (`--upgrade`) is left out and an
  `any_of` rule has no field. A command gets `one_of`, the choice it requires, one alternative per
  option (`[["sheet"], ["bbox"], ["geometry"]]`); the options keep their `one_of` group, and the
  optional target (`output_dir` or `root`) and the second group of `soil hsg` (`depth` or
  `depth_rule`) are no choice of the command. Keys without a value are left out; `elevation
  download`, the largest page, grows from about 17,000 to about 17,300 characters.
- `commands schema --form` (`command_schema(command, *, form=False)`, the argument `form` of the
  MCP tool `kartograf_commands_schema`): the page of a form, whose options also carry `section`
  (the English title of their `--help` section) and `i18n.pl` (the Polish `description`, `section`
  and `enum`, the Polish meaning of each allowed value by the value as text), up to 50,000
  characters (DOC-1.7; `elevation download` about 30,000); the default page has neither (J2). A
  `form` that is no switch is a `validation_error` (`details.option` `form`).
- The Polish meaning of every allowed value: the meanings of `kartograf.catalog.meanings` are
  catalog messages of the new area `kartograf.messages.meanings` (the English text unchanged, its
  Polish twin beside it), and a contract test asks every allowed value of every option for both.
  The sentence of a `one_of` group after the description of each of its options (`Give exactly
  one of ...`) is a catalog message with its Polish twin as well.
- `rest`, the route of a command on `kartograf server` ([ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) decision 2), in every entry of
  `kartograf-commands/1` and every row of `kartograf-command-list/1` (`RestEntry`, `{method, path,
  key}`, or `null`), derived by `kartograf.catalog.build.rest` from the group, kind, effects and
  options of the command, never declared: `null` for the groups `store`, `cache`, `config` and
  `gui` and for a command that writes, `POST` with `key` true for a data command, `POST` for a
  read-only command with an option of type `object`, `GET` for any other; the path is
  `/api/v1/<group>/<verb>`. The rows of the list also carry `effects` (Nogat AGI-2.4); the list
  grows from about 10,000 to about 16,000 characters of compact JSON.
- `schemas/nogat/` holds Nogat's `commands-1.schema.json`, `command-list-1.schema.json` and
  `server-1.schema.json` of `develop` `f5f6e67`, copied byte for byte (its README names the
  commit of each file); `tests/contract/test_commands_schema.py` validates both pages of every
  command against commands-1 and the list against command-list-1.

#### Where the files of a plan come from, and the detached plan (ADR-063 decisions 3 and 4, errata 1 and 2)

- `kartograf-plan/1` grows additive keys (store and plain plans alike), filled from what the
  check already reads and with no request more (no `HEAD` for a size): each item has `source`
  (the registry key of its source, `null` for the position of the track `store`), `fetch`
  `{url, size_bytes, sha256}` when the file is the bytes at `url` unchanged (a field `null` when
  the check does not know it: the size comes from the `Content-Length` of the probe of an `http`
  channel in a store plan or the length of an ATOM feed; the GUGiK and WFS index records name
  none, and `sha256` is for a file downloaded whole whose SHA-256 the registry pins, which none
  is yet), otherwise `fetch_reason`: `credentials` for a source whose `auth` is not `none`
  (CORINE of CLMS, the WMS preview too; before `built`) or `built` for a file Kartograf builds.
  The plan lists `sources`, one `{key, provider, license: {id, attribution, url}, auth}` per
  source in the order of its first item, as `<group> list-sources` writes them; `merge` joins
  them without repeats; a 0.9.0 plan without them still loads (`UpdatePlan.from_dict`). Library
  types `kartograf.download.plan.Fetch`, `PlanSource` and `ArchiveMember`; `PlanItem.source`,
  `fetch`, `fetch_reason`, `archive`, `UpdatePlan.sources`.
- A file read out of an archive the registry pins names it instead of a `fetch` ([ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md)
  erratum 1): the members of a CAMELS-PL release stay `built` with no `fetch.sha256`, and their
  items carry `archive` `{url, size_bytes, member, sha256}` (the ZIP of the release and its size,
  the path of the member, the SHA-256 of the file), store and plain plans alike; `archive` is
  `null` for every other file.
- The tracks, classified by what they store: `fetch` for a PL sheet (`pl_sheet`: the URL of its
  index record; a sheet whose index failed has a `fetch` without a URL), a PL LAZ tile
  (`laz_tile`), a CZ contour ZIP (`cz_sheet` of `cz_contours`), a package of `unit_package`
  stored as published (a URL template or the record of an index), a file of an ATOM feed (its
  URL and length from the feed in a store plan; a plain or detached plan asks no feed and names
  the file the metadata cache holds from the last read of its dataset feed, younger than the TTL
  of the cache, else a `fetch` without a URL and `fetch_reason` `feed_not_cached`; [ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md)
  erratum 2), the SHP package and the raw GPKG package (`keep_raw`) of BDOT10k;
  `built` for a CZ sheet (`cz_sheet`: the GeoTIFF unpacked from the openzu ZIP with its CRS
  written, or an ImageServer export), a CZ LAZ file (`cz_laz`: unpacked from its ZIP), a PL or
  CZ cutout (`pl_cutout`, `cz_cutout`), the GeoPackage merged from a BDOT10k package, a
  SoilGrids raster and HSG (`landcover`, `hsg`), a GeoPackage written from features
  (`feature_bbox`, the layers of an archive), a member unpacked from a package or the ZIP of the
  chosen classes (`unit_package` with `unpack` or `layers`), the members of a CAMELS-PL release
  read by range requests (`release_files`, `zip_range`), the `ATTRIBUTION.txt` of a plain write
  ([ADR-064](decisions/0064-provider-lines-of-gugik-soilgrids-and-cuzk.md)), and the four files of a CZ orthophoto sheet (`cz_orto`: members of its ZIP).
- `check_command(..., detached=True)`: the plan of a request for another machine, as a plain write
  into a directory that does not exist (a fresh name in the temporary directory, never created),
  answered as the write into `.`: `output_dir` `"."`, the `path` of each item relative to it (a
  relative POSIX path in the document: `EncodeContext.relative_paths`), every file `write`.
  `detached` with `output_dir` or `root` is a `validation_error` naming the option
  (`exclusive_options`); the options a plain write refuses (`all_campaigns`) stay refused.

#### Scripts for another machine: `script generate` (ADR-063 decision 5)

- `kartograf script generate --shell bash|powershell` (group `script`, MCP tool
  `kartograf_script_generate`, read-only, family `data`; library `generate_script` ->
  `ScriptResult`, the new document `kartograf-script/1` `{shell, kind, text, files, left_out,
  notices}` with `ScriptFile` `{name, unit, url, size_bytes, sha256, source}` and `LeftOutFile`
  `{name, unit, reason}`): the script of a data command for the user's own machine, printed on
  stdout and never written; a path of the line or `--target` is text, and a leading `~` is the
  home directory of the machine that runs it ([USAGE 1.15](USAGE.md#115-scripts-for-another-machine-script-generate)).
- `--command LINE` alone is the Kartograf script (`kind` `kartograf`): it pins
  `kartograf @ git+https://github.com/Daldek/Kartograf.git@v<version>`, stops with uv's
  installation guide when `uv` is missing, installs the tag with `uv tool install` when
  `kartograf` is missing, runs the line with `kartograf` of the pinned version or else with
  `uvx --from`, and first stops naming `CLMS_CREDENTIALS` when a keyed source of the line has
  neither the variable nor, on macOS, the Keychain item `clms-token`; the script reads no key.
- `--direct` is the direct script (`kind` `direct`): `curl` or `Invoke-WebRequest` of each file
  of the plan that is the bytes of a URL, into the target (`--target`, by default the line's
  `-o` or `--root` as typed, else `.`) through a `.part` file, with the size the plan knows and
  the SHA-256 the registry pins checked, and the plan's provider lines of the files merged into
  `ATTRIBUTION.txt` (no line twice; [ADR-064](decisions/0064-provider-lines-of-gugik-soilgrids-and-cuzk.md), below). The plan is the detached plan of
  `--command` or a saved plan of `--plan FILE`, whose names, URLs and SHA-256 are checked first
  (a plan of 0.9.0 without the fetch fields is refused). The header and
  `left_out` name each file left out with its reason: `credentials`, `built`,
  `feed_not_cached`, `no_url` (a `fetch` without a URL), `check_failed`, or the conflict of its
  target (`duplicate_output_name` for two files of one name in a store plan, `output_exists`,
  ...). A PowerShell script is ASCII, its non-ASCII characters written as `[char]` codes.
- `UnsupportedError` (registry `unsupported`, exit 15): `development_version` (a Kartograf script
  of a version that is not `X.Y.Z`, which no tag pins; `details.version`) and `no_direct_files`
  (a plan none of whose files a URL serves; `details.files` with their reasons).
- The MCP server holds the input paths of a line `kartograf_script_generate` plans with
  `direct: true` (`geometry`) to the rule of its own paths: absolute, inside `--allow-dir`.

#### The line of a call: `commands parse` and `commands format` (ADR-063 decision 6)

- `kartograf commands parse --line LINE` (library `read_command_line(line)`, MCP tool
  `kartograf_commands_parse`) and `kartograf commands format --command COMMAND --options JSON`
  (`write_command_line(command, *, options=None)`, `kartograf_commands_format`; both read-only,
  no network, family `discovery`) answer the new document `kartograf-command-line/1`
  (`CommandLine` `{command, options, run, line}`): the options of the call proper, the other
  options of the call as `commands schema` names them (`output_dir` or `root` as typed, `check`,
  `update` `upgrade` or `force`, `plan` a file, `workers`, `summary`) and the canonical line
  (`format_command`, without the flags of the CLI alone: `--json`, `--quiet`, `--inject`).
  `read_command_line` reads back the line `write_command_line` writes, the form a GUI's command
  form reads and shows (DEV-15.17). Neither checks the values against the rules of the command
  (`validate_command`, `check_command`); an option the command does not have, `update` other than
  `upgrade` or `force` and a `plan` given as a document are a `validation_error` naming it.
- The catalog kind `json`: an option whose value is a JSON object, its text on the CLI
  (`--options '{"product": "nmt"}'`; not an object: `validation_error` naming the option),
  `{"type": "object"}` in the MCP schema.

#### The read-only HTTP server: `kartograf server` (ADR-063 decisions 2, 7 and 8)

- `kartograf server [--host 127.0.0.1] [--port 8065] [--lang pl|en]` (extra `server`, Starlette
  `>=1.9,<2` and uvicorn `>=0.54,<1`; `kartograf.server`) serves the catalog read only at
  `/api/v1/<group>/<verb>`, each route the `rest` of its catalog entry: the catalog and the
  queries without paths (`GET`, the options in the query), `commands format` and `script
  generate` (`POST`, a JSON body of at most 4 MiB, reason `body_too_large` over it) and the plans
  of the twelve data commands (`POST ...?check=true` only: the detached plan, [ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) decision 4).
  The answer is the envelope `kartograf-result/1` with `Content-Language: en`. Like
  `kartograf-mcp` it is outside the catalog; it stops gracefully on Ctrl+C or `SIGTERM` and ends
  with 0, a port in use is `conflict` (`port_in_use`, exit 4), a missing extra
  `missing_dependency` (6).
- It runs nothing, writes no data and reads no key: `403 forbidden` with `details.reason`
  `writes_disabled` (a data command without `check=true`, or with `update`, `plan`, `workers` or
  `summary`), `path_option` (an option with a `path_role`, and the input file of a line a direct
  script would plan) and `not_served` (`store *`, `cache *`, `config show`: `rest` `null`).
- Errors are `application/problem+json` (RFC 9457, AGI-6.3): `type` (the registry page of the
  code), `title`, `status`, `detail`, `instance`, `code`, `hint`, `details` and, for a
  `validation_error` naming its options, `errors[]` with a JSON Pointer into `/query/` or
  `/body/`; their texts follow `Accept-Language` (`pl`, `en`; `Content-Language`, `Vary`,
  AGI-6.4). No route is `404 not_found`, another method `405 method_not_allowed` with `Allow`, a
  failure of the server `500 internal_error` with a fixed text (the cause in the app log).
- `GET /api/v1/server` answers `nogat-server/1` (`api` `{"1": "/api/v1"}`, capabilities
  `catalog`, `plan`, `script`; AGI-6.7) and `GET /api/v1/openapi.json` OpenAPI 3.1 built from the
  catalog (`operationId` the `operation_id`, options, examples, problems; `servers` the relative
  `../v1`, so it reads right behind Latarnik's `/kartograf/v1/`; AGI-6.2).
- Limits per client (the peer address, or the right-most `X-Forwarded-For` address that is no
  trusted proxy, AGI-6.9; addresses in memory for their window only): `request_limit` per
  `request_window` (300 per 60 s, DEV-15.9) and `plan_limit` per `plan_window` (20 per 600 s; a
  plan or a direct script of a line, counted after its options are checked) answer `429
  rate_limited` with `Retry-After` (`details` `reason` `request_limit` or `plan_limit`,
  `retry_after_s`, `limit`, `window_s`); `plan_max_units` (500) bounds the units of a plan
  (`validation_error`, reason `too_many_units`). The plans share the server's metadata cache,
  whose index answers younger than `index_max_age` (1 day) are reused.
- Logs `nogat-log/1` with Nogat's `nogat_logging.py` copied byte for byte
  (`kartograf/server/nogat_logging.py`; DEV-12.4 to DEV-12.9): access, application and
  lifecycle records in `<state_dir>/kartograf/logs/<kind>-YYYY-MM-DD.jsonl`, deleted after 14
  days, no client address; standard error gets the lifecycle and the errors reduced to their
  type. Daily totals in `<data_dir>/kartograf/stats.jsonl` (DEV-15.11): `visitors`,
  `analyses_run` (plans and scripts), `page_views`, and `stations_opened` and `downloads`
  always 0.
- Settings (DEV-18.1; `nogat.toml` `[kartograf]` and `KARTOGRAF_<KEY>`, `config show`):
  `state_dir` (also `NOGAT_STATE_DIR` and `[nogat]`; the user state directory of `nogat`),
  `index_max_age` (86400), `plan_limit` (20), `plan_window` (600), `plan_max_units` (500),
  `request_limit` (300), `request_window` (60), whole numbers of at least 1, and
  `trusted_proxies` (`127.0.0.1`; a TOML list, or addresses joined by `,`); an invalid value is
  `invalid_config`. Library: `kartograf.config.state_dir`, `limit`, `trusted_proxies`.
- Three exceptions of the REST interface, in `kartograf.__all__`: `NotFoundError` (`not_found`,
  reason `unknown_route`, `details.route`), `MethodNotAllowedError` (`method_not_allowed`,
  `details.method`, `details.allowed`) and `RateLimitedError` (`rate_limited`); the last two have
  no exit code in the registry. `ForbiddenError` gains the reasons `writes_disabled`,
  `path_option` and `not_served`.
- The extras `server` and `gui` (the same two packages; `gui` for `kartograf gui serve`);
  `httpx2` in `dev` for Starlette's `TestClient` and `playwright>=1.64,<2` for the browser
  tests of the page (`tests/e2e/`, marker `e2e`).

#### The provider lines G, SG and Z of GUGiK, ISRIC SoilGrids and ČÚZK (ADR-064)

- The files of GUGiK, ISRIC SoilGrids and ČÚZK carry the lines of Nogat DEV §20 (DEV-20.9 to
  DEV-20.11): G `Źródło: Główny Urząd Geodezji i Kartografii – GUGiK, <products> (wytworzono
  <period>, pozyskano <date>); dane przetworzone`, SG of ISRIC and Z of ČÚZK. `<products>` is the
  product as its provider names it, from `_data/line_products.json` (one name per registry key
  of the 74 GUGiK and ČÚZK descriptors: NMT, NMPT, BDOT10k, PRG, …, DMR 5G, ZABAGED, RÚIAN, …);
  `<period>` the year the data were created (the store's `data_year`: the flight, the index
  record, the edition, the year of the request; else the year of `extra.http.last_modified`;
  else `b.d.`, as for a WCS, WFS, OGC API or ImageServer answer built at the request);
  `<date>` the UTC day of `downloaded_at`. Lines of one row merge into one: the products each
  once, the years first–last (`2020–2025`), the days first – last (`2026-03-24 – 2026-10-29`).
  Example: `Źródło: Główny Urząd Geodezji i Kartografii – GUGiK, NMT (wytworzono 2022,
  pozyskano 2026-11-25); dane przetworzone`.
- The `kartograf-download/1` reports (`DataReport`, `CollectionReport`, `LandCoverReport`,
  `SoilReport`, `HsgReport`) and `kartograf-plan/1` gain `attribution` and `terms_notice`
  (arrays of strings) as their last keys (DEV-20.6, DEV-20.7): a report's lines are those of
  its `files`, `raw` and `inputs`, merged in the order of DEV-20.4, an old version's line
  recomputed from its sidecar; a plan's are those of its positions as it knows them (G and Z
  name their products, `<period>` the year a position names, `<date>` `b.d.`; the lines of a
  CAMELS-PL release; else the registry's text of the source). A plan file without them loads.
- Every plain write (`-o DIR`) writes `DIR/ATTRIBUTION.txt` (DEV-20.5): the lines of each file
  are merged in as the file is placed (UTF-8, one per line, the attribution lines and then the
  terms lines, nothing removed), and the report lists it last in `files[]` (`written` or
  `replaced`) when the write changed it; the HSG's input rasters add nothing. A path
  `ATTRIBUTION.txt` that is no readable UTF-8 file is a `conflict` (`output_exists`, exit 4)
  before any request without `--force`. The plan of a plain write, detached too, lists it as
  one position after the files (`write`, `replace` or `conflict`; `fetch_reason` `built`) when
  the lines of its files to write or replace would change it; a merged plan keeps one.
- Library: `kartograf.attribution` `source_line`, `created_years`, `file_lines`, `period_text`,
  `date_text`, `date_parts`, `add_lines`, `attribution_refusal` and `UNKNOWN` (`b.d.`);
  `LicenseInfo.line` (`G`, `SG`, `Z`; not written into a document); `VersionedFile.lines`;
  `kartograf.sources.sidecar.built_sidecars`.

### Changed

- CAMELS-PL's line L is the citation that the data description of the release asks for
  (Nogat standard 1.6, DEV-20.12, ECO-100): „Źródło danych: Brzezińska, W., Marcinkowski, P.,
  Dolich, A., Perz, A. E., Maharjan, A., Piniewski, M., Kardel, I., Loritz, R., & Wrzesiński, D.
  (2026). CAMELS-PL: hydro-meteorological time series and landscape attributes for 869
  catchments in Poland (Version 2.1.0) [Dataset]. Zenodo. https://doi.org/10.5281/zenodo.23275336,
  licencja CC BY 4.0 (…)” (2.0.0 its own version and DOI), in the sidecar (`license.attribution`,
  `extra.attribution`), the `ATTRIBUTION.txt` of a plain write and the `attribution` of plans
  and reports. The fields come from the new `_data/release_citations.json`, by the DOI of the
  release, read from both descriptions on 2026-11-30; `kartograf.attribution.release_lines`
  fills them (was `download.releases.release_lines`, which filled the record's year). The L of
  Kartograf 0.9 („CAMELS-PL 2.1.0 (Brzezińska i in., 2026), …”) is read as the full L of its
  release (DEV-20.4): a plain write into its directory leaves L once, in full, and the report of
  a version it stored cites in full, while the version's sidecar is never rewritten. [ADR-062](decisions/0062-camels-pl-catchments-and-gauging-stations.md)
  erratum 2.
- Nogat kit 1.4.1 of Nogat `1fc158e` copied into `src/kartograf/gui/web/nogat/` (DEV-15.6;
  `nogat.json` names the kit's version and manifest SHA-256): the chart readout steps over every
  series' x values and the readout box re-picks its side from its measured width (ECO-099);
  `nogat-command-form.js` carries the K1 fix; `nogat-basemaps.js` watches a base map's first
  tiles by their own states (MapLibre's `areTilesLoaded`, at each failure and when the map is
  idle), so a base map whose first tile fails while its other tiles still load is no longer
  marked „Podkład nie odpowiada” (kit 1.4.1). `schemas/nogat/error_registry.json` is the
  registry of Nogat `develop` `1fc158e` (`standard_version` 1.5; since 1.4 the meanings of
  `not_found`, `conflict` and `forbidden` name their `details.reason`s) and `kartograf._errors`
  is regenerated; the copy is taken again from the release set's commit, which sets the
  standard's version. `.github/workflows/ci.yml` and `live.yml` are the Nogat templates again:
  Windows runs and is reported but does not block (ECO-097), `setup-uv` v10.4.0, the dependency
  audit's list of ecosystem packages.
- The sidecar `license.attribution` of a GUGiK, SoilGrids (the HSG raster too) or ČÚZK file is
  its filled line G, SG or Z, no longer Kartograf's ASCII text of the source; `license.id` and
  `url` stay. Version sidecars written before are never rewritten and keep the old text (so
  does Archiwista's index of them). CAMELS-PL is unchanged; CORINE (CLMS) and PGW keep the
  registry's text. `list-sources` and a plan's `sources[].license.attribution` keep the
  registry's texts.
- `_data/provider_lines.json` follows Nogat standard 1.3: the rows W and WP of PIG-PIB and the
  terms line RW are added, and G, SG and Z take the orders 9, 10 and 11.
- The `ATTRIBUTION.txt` of CAMELS-PL is that of the generic plain write: `download/releases.py`
  no longer writes or plans it itself. `ATTRIBUTION.txt` is no unit: the `items` of
  `kartograf-result/1` leave out its file in a report and its position in a plan (a plain
  write of CAMELS-PL listed it as an item before).
- The direct script (`script generate --direct`) writes into `ATTRIBUTION.txt` the plan's lines
  of the files it downloads, `<date>` the UTC day it runs (bash `date -u +%F`, PowerShell the
  invariant-culture UTC date), each line the file lacks appended; a rerun on another day adds
  its own G or Z line. The GUI's strip `<nogat-sources>` reads the plan's `attribution` and
  `terms_notice` (the kit shows GK, SK and ZK) and declares as `screenLines` only the registry
  texts of CLMS and PGW; the position of `ATTRIBUTION.txt` has no footprint.
- Documentation: [ADR-064](decisions/0064-provider-lines-of-gugik-soilgrids-and-cuzk.md) (amends [ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decisions 3, 6 and 10, [ADR-062](decisions/0062-camels-pl-catchments-and-gauging-stations.md) decisions 8 and 9 and
  erratum 1, [ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) decision 5 (c), erratum 1 and decision 9); the deviation DEV-20 leaves
  `CLAUDE.md`; the release finding E2-04 is closed.
- `src/kartograf/_output_schema.py` is regenerated from the new commands-1, whose `command_name`
  reserves the groups `server` and `jobs` (AGI-6.1).
- The command layer converts each value a call gives beside its options by the kind of its
  parameter (`check_call`): the `plan` of `script generate` is the document of a plan, as the
  targets are paths. `--plan` needs `--check` or `--upgrade` only in the commands that have
  `--upgrade`. A document without a verdict passes its `notices` to the envelope
  (`outcome_of`), so `--json` of a direct script carries the notices of its plan.
- The MCP server serves 37 tools (`kartograf_script_generate`, `kartograf_commands_parse`,
  `kartograf_commands_format`), the catalog has 42 commands and the group `script`;
  `AGENTS.md`, `llms.txt` and the [USAGE](USAGE.md) tables 8.3 and 8.6 are regenerated.
- `ErrorReport.exit_code` and `registry_exit_code` are `int | None`: `None` (`null` in
  `kartograf-error/1`) for a code of the REST interface alone, which no command line raises
  (`method_not_allowed`, `rate_limited`); `ErrorReport.exit_status` is the status a process ends
  with (1 for those). `ErrorCodeSpec.cli` false keeps them out of the exit code table of the CLI,
  the guide for agents and the error table of [USAGE 8.3](USAGE.md#83-exit-codes-and-error-codes) shows `-` for their exit code.
- `kartograf.catalog.tools.option_schema` (was `_property`) is public, the schema of an option in
  an MCP tool and in the OpenAPI document, and `PLANNED_LINES` (the line `script generate` plans)
  moved from `mcp_server` to `kartograf.script`, shared by both servers.
- The description of `commands schema` names the rules of the options and the server route, and
  the command has a third example, `--form --json`; [USAGE 8.4](USAGE.md#84-command-catalog) and [ARCHITECTURE 4.11](ARCHITECTURE.md#411-interface-for-agents-command-catalog-documents-and-mcp-server-adr-046) describe the
  fields, `--form` and `rest`.
- `kartograf.download.fetch.inspect_version` takes the `source` and the `fetch` of its position
  (keyword-only, required); the callable type of a download of `fetch_version` is `Download`
  (was `Fetch`, now the type of the plan).
- `resolve_atom_file` also stores the file it picks from a dataset feed in the metadata cache
  (`atom_cache`, under a key of its own; `cached_atom_file` reads it back without a request,
  `MetadataCache.peek_atom_entries` in refresh mode too), and `cache stats` counts these entries
  with the feed indexes: its line is `ATOM feed entries` (was `ATOM feed indexes`).
- ASCII is a rule of the terminal, not of the message catalog ([ADR-053](decisions/0053-message-catalog-and-english-machine-output.md) amendment 1, [ADR-037](DECISIONS.md#adr-037-cli-and-api-consistency)
  erratum 4): a Polish text of the catalog may carry its diacritics, the English one stays ASCII.
  `kartograf.messages.fold` folds the 18 Polish letters to ASCII one for one, and
  `localize(text, lang, folded=True)` renders a catalog message for a terminal: its catalog texts
  folded, the values it carries (a path, the name of a unit) as they are. The CLI prints every
  catalog text so (`cli._language.localized`): the status lines and tables, the `Info:`,
  `Warning:` and log lines, the `Error:` line (also of `kartograf server`), and the help, the
  metavars and the usage errors of the parser; what the terminal shows does not change. A
  `Notice` checks only its English message for ASCII, so `Notice.localized("pl")` may carry
  Polish letters. The guard test checks the English texts for ASCII and the Polish ones for the
  placeholders and the Polish letters, and `tests/contract/test_cli_language.py` runs lines of
  the CLI with the Polish catalog accented and folded and asserts the same ASCII output.
- The Polish texts of the message catalog are written with their letters (ą ć ę ł ń ó ś ź ż):
  `Message.localized("pl")`, `KartografError.localized("pl")`, the notices' `i18n.pl` and the
  Polish texts of `commands schema` (`i18n.pl`) read „Górna granica”, not „Gorna granica”. The
  terminal folds them, so the CLI prints what it printed before. `messages/legal.py` stays
  ASCII: its attributions go into sidecars and are the same in both languages. A Polish
  `hint` of `error_report(lang="pl")` (the problem documents of `kartograf server` for
  `Accept-Language: pl`) keeps its Polish letters; an English hint stays ASCII, another
  character escaped as before. The Polish notice of sources off the pixel grid agrees in
  number with its count („leżą” for 2 to 4).
- Documentation of the GUI, plans and scripts: [ADR-063](decisions/0063-gui-plans-scripts-and-a-read-only-server.md) (errata 1 and 2, amendment 1), then
  [USAGE 1.16](USAGE.md#116-the-gui-plans-and-scripts-in-a-browser-gui-serve) (`kartograf gui serve`: options, the page,
  the settings `basemaps`, `basemap_mirrors`, `basemap_extra`, `[nogat.gui]`, `[nogat.operator]`)
  and 4.3 (the keys `source`, `fetch`, `fetch_reason`, `archive` and `sources` of a plan); README
  (the GUI, `script generate` among the capabilities); [ARCHITECTURE](ARCHITECTURE.md) (the packages `gui` and
  `script` in the layer graph and the module tree, the GUI in 4.11); [SCOPE](SCOPE.md) 3.33 (`kartograf gui
  serve` and the read-only `kartograf server` are no longer 1.0+ or Archiwista's alone, the counts
  of commands and documents, Starlette and uvicorn); `CLAUDE.md` (the release state, `gui/` in the
  code map); ADR-063's status names its errata, its amendment and what is implemented.
  `AGENTS.md`, `llms.txt`, `_output_schema.py` and the [USAGE](USAGE.md) tables needed no
  change.
- Tests of the GUI (offline): `tests/contract/test_parity_rest.py`, REST = API =
  CLI of every served `GET` example, of `script generate` and of its error, and the detached plan
  of a LAZ request through the server against recorded WFS answers.
- Browser tests of the shared base maps (`tests/e2e/test_basemaps.py`), each at 1440 × 900 and
  390 × 844 px against the real
  server, its `site.json` and its CSP, the providers' requests answered by Playwright's routes:
  the switcher's entries in the catalogue's order with „bez podkładu” last, in Polish and
  English, opening on `openfreemap`; a choice drawn from its own provider under the page's
  layers, the view kept and the choice kept across a reload (`nogat-basemap`), an id no
  longer allowed opening on the default; no switcher and no request off the origin without
  base maps; the area and a plan's footprints over each base map; the credit in MapLibre's
  control, never in `<nogat-sources>`, folded behind „i” at the first drag on a phone; a
  provider answering 503 (tiles or TileJSON) marked and named on the map, the others
  selectable. The e2e fixtures add `basemaps_url` (every entry) and `narrowed_url`
  (`basemaps` of two entries).

## [0.9.0] - 2026-11-25

Changes since 0.8.2, to be released as 0.9.0, the next minor release. The release commit
renames this heading to `[0.9.0] - <date>` (REL-2.1).

### Added

#### Catchments and gauging stations of CAMELS-PL (ADR-062)

- `hydro download --product camels --country pl --whole-country [--version 2.0.0|2.1.0]`
  (`download_collection(product="camels", country="pl", whole_country=True, version=None)`;
  `check_collection` and `validate_collection_request` take `version` too, and so does the MCP
  tool `kartograf_hydro_download`): the catchment boundaries and the gauging stations of a
  release of CAMELS-PL (Zenodo), its GeoPackages `CAMELS_PL_catchments.gpkg` and
  `CAMELS_PL_gauging_stations.gpkg` read out of the ZIP of the release and stored as published
  (EPSG:2180) in `hydro/pl_camels/country/pl_catchments.gpkg` and
  `hydro/pl_camels/country/pl_gauging-stations.gpkg` (descriptor `pl.camels.camels`, provider
  `CAMELS-PL`; ECO-086). The registry knows the releases 1.0.0
  (refused: another layout and the licence CC BY-NC 4.0), 2.0.0 and 2.1.0 (the newest, read
  when `--version` is not given), and pins the length of each ZIP and the size, CRC and
  SHA-256 of each file (`ReleaseFilesParams`, `ReleaseFile`, `ReleaseMember` and
  `DatasetRelease` of `kartograf.sources.descriptor`); a file is found by its path pattern
  whatever the root of the ZIP. `--version 1.0.0`, a version the registry does not know and
  `--version` with another product are a `validation_error` before any request. The label of
  a version is the date of the first release with its bytes (`2026-10-07`, `label_source`
  `edition`), so 2.0.0 and 2.1.0, which hold the same bytes, make one version: a stored version
  with the pinned bytes is used without a request, `--force` reads the files again
  (`unchanged`), and `--check` says `current`, `newer` or `missing` without a transfer. The
  sidecar names the release read (`request.version`, `extra.release`), every release with these
  bytes (`extra.releases`) and the published member (`extra.source` `{url, member, crc32,
  read}`); `command_for_file` rebuilds the command with `--version`, and the read API
  (`describe_segment`, `iter_store`) knows the segment `hydro/pl_camels`.
- Members of a ZIP read by HTTP range requests (`transport/zip_range.py`: `read_directory`,
  `fetch_member`, and `local_directory`, `extract_member` for a local ZIP; `transport/http.py`:
  `fetch_range`, `require_partial`, `download_to(headers=)`): the central directory from the
  last 1 MiB of the file (one more request for a directory that begins before it; ZIP64), then
  the local header and the compressed bytes of each member, unpacked (stored or deflated) and
  checked against the size and CRC of its directory entry. A CAMELS-PL read transfers about
  55.5 MB of a 1.67 GB ZIP. A server that does not answer a range request with the range raises
  a `DownloadError` with the reason `range_unsupported`; the CAMELS-PL engine then downloads the
  whole ZIP into the staging directory, reads the members from it under the same checks and
  removes it (`extra.source.read` `archive` instead of `range`).
- The provider lines of Nogat DEV §20 (`kartograf.attribution`; `_data/provider_lines.json`,
  the table of provider lines and the terms lines copied byte for byte): the CAMELS-PL files
  carry S and P of IMGW-PIB and L of their release (DEV-20.12), and after them the terms line
  RD of IMGW-PIB, `Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations`
  (DEV-20.7; decision of 2026-11-24, [ADR-062](decisions/0062-camels-pl-catchments-and-gauging-stations.md) erratum 1), in the sidecar
  (`license.attribution`, one line each; `extra.attribution` S, P and L, `extra.terms_notice`
  RD, parted by `split_terms`), and a plain write (`-o DIR`) of them writes `DIR/ATTRIBUTION.txt`
  beside the two files, listed in `files[]`: the lines merged into an existing file in the order
  of DEV-20.4 and DEV-20.7, none removed. An existing `ATTRIBUTION.txt` that is no readable UTF-8
  file is a `conflict` (`output_exists`) before any request, and `--force` replaces it with the
  lines alone; `--check -o DIR` lists the file as `write`, `replace` or `conflict`.
- `ReleaseLayoutError` (`kartograf.ReleaseLayoutError`, a `DownloadError`; registry code
  `data_error`, `details.reason` `release_layout`, exit 7; `details.version`, `record`, `url`,
  `member`; the hint names the DOI of the release): the ZIP of a release differs from what the
  registry pins (its length, a file found by its pattern not exactly once, a member of another
  size, CRC, compression method or SHA-256), and nothing is written. A Kartograf release that
  checked the new layout reads it.
- The notices `whole_archive` (warning: the server does not answer range requests, so the
  whole ZIP is downloaded) and `newer_release` (info: the record of the CAMELS-PL concept DOI
  resolves to a release newer than every one Kartograf knows, which is not read). Before a
  range read, `whole_country_size` gives the size of the files, the bytes to transfer and the
  size of the ZIP; a failed request of the concept record is a `check_failed` warning of
  `--check` and only a log record of a run.
- `kartograf.testing.build_camels_archive(path, *, version=None)` and
  `build_camels_store(root, *, version=None)` (`CamelsFixture`, `CAMELS_DATASET`,
  `CAMELS_SEGMENT`), for Obserwator's tests: a tiny ZIP in the published
  layout of 2.0.0 or 2.1.0 whose GeoPackages hold six gauges of 2.1.0 (codes, names and points
  as published; fictional rectangle catchments nested as the published ones, a MultiPolygon and
  a ring self-intersection as published), built offline from `_data/camels_fixture.json`, and
  a store written from it by the engine of the command, its range requests answered from
  memory: the version `2026-10-07_<sha8>` of each file with the sidecar of the command.

### Changed

- `parse_command` takes `--version` as the program's flag only before the group: `hydro
  download ... --version 2.0.0` is a call, while `--version` before the group and `-h`/`--help`
  anywhere stay a `UsageError` (before, any `--version` token was one).
- `hydro download` declares the registry code `data_error` (a new `errors` parameter of
  `collection_commands` in `catalog/commands/_collection.py`, `DATA_ERRORS` by default), so its
  catalog entry and MCP tool list it; its summary, description and the texts of
  `--whole-country` and `--check` name CAMELS-PL.
- `emit_sidecar` and `build_metadata` take `attribution=`: the `license.attribution` of a file
  whose lines depend on it (the lines of a CAMELS-PL release); without it the descriptor's text.
- Documentation: [ADR-062](decisions/0062-camels-pl-catchments-and-gauging-stations.md) (amends [ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D1, D2 and D6 and [ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decisions 3 and 6; erratum 1:
  the terms line RD); `CLAUDE.md`
  words the deviation from Nogat DEV-20 anew: the GUGiK, ISRIC and ČÚZK products keep
  Kartograf's own `license.attribution` and no `ATTRIBUTION.txt`, while the CAMELS-PL files
  carry S, P, L and RD; [USAGE 1.14](USAGE.md#114-camels-pl-catchments-and-gauging-stations-poland) describes the product.

### Fixed

- An `ATTRIBUTION.txt` that holds every line is left as it is whatever its line endings:
  `plan_attribution` and `write_attribution` compared its bytes with the LF text, so a file
  with CRLF (written on Windows) or without a final newline was replaced by the same lines
  (`replace`/`replaced` instead of none). They now compare its lines; a file they write stays
  UTF-8 with LF (DEV-14.1).

## [0.8.2] - 2026-11-18

An urgent patch of a gross formula defect (Nogat CMP-9.1, CMP-9.2), released outside the
release plan.

### Fixed

- USDA texture classes on the lines clay = 20 % and clay = 27 % follow the Soil Survey Manual
  (2017, ch. 3, pp. 122-124; Nogat TRIAGE T17, [ADR-025](DECISIONS.md#adr-025-texture---hsg-mapping-and-the-canonical-usda-triangle-070-audit) erratum 1).
  `classify_usda_texture`/`classify_usda_texture_array` (and so `soil hsg`, `calculate_hsg`,
  `hsg_from_rasters`) used `7 <= clay <= 20` for sandy loam and `7 <= clay <= 27` for loam,
  where the SSM says "7 to less than 20 percent clay" and "7 to less than 27 percent clay"; the
  rules are now `clay < 20` and `clay < 27` (clay as a share of clay + sand + silt), and every
  other class limit was checked against the SSM wording and agrees. Affected compositions:
  clay exactly 20 % with sand > 52 % (was sandy loam, is sandy clay loam) and clay exactly 27 %
  with sand more than 20 to 45 % (was loam, is clay loam) — 50 of the 5151 integer-percent
  compositions (28 + 22, 0.97 %) and 500 of the 501 501 integer g/kg compositions (280 + 220);
  each changes HSG from **B to C**, no other point changes. Hydrolog's classifier takes the same
  fix; both classify every composition identically. **Finding and recomputing affected
  results:** HSG rasters computed by 0.7.0-0.8.1 (sidecar `kartograf_version` 0.7.0 to 0.8.1)
  differ from a recomputation only on cells whose clay is exactly 20 % or 27 % of the sum
  (e.g. 200 or 270 g/kg in a sum of 1000) where the other limits make them sandy clay loam or
  clay loam; those cells were B and are C, so CN derived from them changes by one group. A
  store reuses an HSG version for the same input sha256 (also with `--force`), so upgrading
  alone does not recompute it: run `kartograf soil hsg ... --output-dir DIR` (a plain write is
  never reused), or in a store delete the HSG version directory
  (`hsg/<segment>/versions/<hierarchy>/<label>_<sha8>/`, or the whole `hsg/<segment>/`) and run
  the same `kartograf soil hsg` again; the local SoilGrids inputs are used, nothing is
  downloaded ([USAGE](USAGE.md), HSG section). Texture classes returned by the functions for such
  compositions change the same way.

## [0.8.1] - 2026-11-18

Changes since 0.8.0, to be released as 0.8.1: defect fixes only (decided 2026-11-17). The
release commit renames this heading to `[0.8.1] - <date>` (REL-2.1).

### Fixed

- A root or an output directory in Obserwator's data root is refused like one in any other
  store (C1 of Nogat's integration run of `candidate-5`; DEV-19.12, Obserwator ADR-017).
  `marker.STORE_MARKERS` named `kartograf-store.json` and `obserwator-store.json` but not
  `obserwator-data.json`, the marker of the data root beside Obserwator's raw root, so
  `store init --root`, `--root` and `-o` inside such a root were planned as `write`, a Kartograf
  store was made there, and Obserwator then refused its own root (`nested_store`). Such a root
  is now `conflict` `nested_store` (a root in it, the root itself or one with it below) or
  `output_in_store` (`-o`), before any request, as for the other markers.
- The `conflict` `nested_store` has a hint (C5 of Nogat's integration run of `candidate-5`;
  ERR-5): a root inside a store names that store to keep out of, a root that is the store of
  another tool asks for another directory, and a root with a store below it names the store to
  move out. Before, its error document had no `hint`, unlike `not_empty` and `no_marker`.
- `--sheet` given more than once in a command line is a usage error (`validation_error`,
  reason `usage`, exit 2) with `details.option` `sheet` and a hint to give it once, in the CLI
  and in `parse_command` (E5a-01 of the scenario test of 2026-11-15/16). argparse kept the last
  value and dropped the others without a word: `elevation download --sheet A --sheet B --sheet C
  ... --check` exited 0 with a plan of the sheet C alone, and the run would have fetched C alone.
  `--sheet` keeps its one value (a coarser code expands to its sheets); several sheets are
  several calls. The other flags keep the last value as before.

## [0.8.0] - 2026-11-16

Everything below ships in 0.8.0: the release commit renames this heading to
`[0.8.0] - <date>` (REL-2.1). The release closed on 2026-11-16 as a member of the
first joint release of the ecosystem (Nogat release set `candidate-6`); the changes merged
after the freeze of 2026-11-03 were admitted by decision ([ADR-060](decisions/0060-grid-cell-size-against-the-index-record.md), [ADR-061](decisions/0061-hsg-from-the-least-permeable-layer.md), the CI
fixes; the PGW data and the size-probe fixes on 2026-11-16).

### Added

- `soil hsg --depth-rule least-permeable` (`calculate_hsg`/`check_hsg(depth_rule=...)`; [ADR-061](decisions/0061-hsg-from-the-least-permeable-layer.md),
  Hydrograf's request; admitted during the freeze):
  the HSG of the least permeable SoilGrids layer of 0-100 cm instead of one `--depth`. It reads
  clay, sand and silt at 0-5, 5-15, 15-30, 30-60 and 60-100 cm, classifies each layer's USDA
  texture and takes per cell the layer with the lowest saturated hydraulic conductivity of its
  class by Rawls, Brakensiek & Saxton (1982); the group is that layer's by the texture table
  ([ADR-025](DECISIONS.md#adr-025-texture---hsg-mapping-and-the-canonical-usda-triangle-070-audit)). A cell without data in any layer is 0. The raster is a version of
  `hsg/global_soilgrids_0-100cm_least-permeable_mean/`; its sidecar records `depth` `0-100cm`,
  `depth_rule`, `depths`, `ksat` and the `depth` of every source file; the input units are
  `<property> <depth> <unit>`. Exactly one of `--depth` and `--depth-rule` (catalog `one_of`
  group `depth`; `--depth` is no longer `required` in the catalog). Without the rule the
  results, segments and sidecars do not change.
- A lock of a project manifest that stays past the wait of a change (5 s) is
  `ProjectLockedError` (a `ValidationError`: `validation_error`, exit 2) with `details.reason`
  `project_locked` and the lock directory in `details.path`; a task of `project download`
  whose pins met it fails with that reason. The name of the lock is public:
  `kartograf.PROJECT_LOCK` (`.kartograf-project.lock`; `kartograf.project.manifest.LOCK_NAME`
  is renamed). Requested by Archiwista, which recognised a left lock by the directory beside the
  manifest ([ADR-040](DECISIONS.md#adr-040-project-manifest-and-pinned-versions) erratum 3).
- `MetadataCache(..., refresh_ttl_seconds=0)` and `MetadataCache.index_area_keys(prefix)`
  ([ADR-056](decisions/0056-shared-index-answers-and-refresh-ttl.md)): in refresh mode (a check, `--upgrade`, `--force`) an entry younger than
  `refresh_ttl_seconds` is read in every table, so a caller that plans right after
  `check_availability` with the same cache asks the index nothing; the default `0` keeps
  `--check` asking the source for everything.
- `find_sheet_outlines(bbox, target_scale, sheet_system) -> list[SheetOutline]` ([ADR-055](decisions/0055-pl2000-zones-by-powiat.md)): the
  sheets of `find_sheets_for_bbox` with their PL-2000 `zone` (`None` for PL-1992), the
  `outline` a map draws (GeoJSON in EPSG:4326: the sheet with its edges split at 1 km, and for a
  PL-2000 sheet that a zone boundary cuts, its part inside its zone; the outlines of two zones
  never overlap) and `bbox`, the WGS84 envelope of the whole sheet (its size also when the
  outline is a part of it). For Archiwista's sheet grid.
- Sheet and campaign details in the availability report (KD-1, KD-2; [ADR-047](DECISIONS.md#adr-047-sheet-and-campaign-details-in-the-availability-report-kd-1-kd-2);
  added to the prepared 0.8.0 release before tagging): new fields of
  `AvailabilityCombination` - `full_m2` (land within full sheets, lower
  bound; in PL `complete` if and only if `full_m2 == land_m2`; CZ:
  area within sheets with a file - a complete combination may have
  `full_m2 < land_m2` when the area extends beyond the index sheets),
  `sheet_records` (records that `download_hint` downloads: `sheet`,
  `campaign`, `acquisition_date`, `published`, `full_sheet`, `url` - NMT/NMPT
  the latest sheet record and, with `--full-sheet`, the latest full one; LAZ tiles
  of the coverage selection from among the combination's tiles; LAZ limitation: the command does
  not have a sheet system and selects from PL-1992 and PL-2000 tiles at once, so for a year
  with both systems the downloaded tiles may differ from `sheet_records`)
  and `campaign_coverage` (each campaign separately: `complete`, `full_m2`); new
  types `AvailabilityRecord`, `AvailabilityCampaign` in `kartograf.__all__`;
  schema `kartograf-availability/1` additively.
  `kartograf elevation availability --details` adds in PL the share of land
  in full sheets (rounded down, `<1%`), campaigns separately and the campaigns of records to
  download.

- Interface for AI agents, JSON documents ([ADR-046](DECISIONS.md#adr-046-interface-for-ai-agents-json-documents-error-codes-command-catalog-and-mcp-server), [USAGE 9](USAGE.md#9-settings-and-directories); added to the
  prepared 0.8.0 release before tagging): `--json` in every CLI command
  (36 leaf commands and `catalog`) - stdout is exactly one document
  `kartograf-<kind>/1` (16 schemas, first key `schema`), without a progress bar
  and status line; an error is `kartograf-error/1` on stdout (also a syntax
  error), stderr empty. The documents are produced by the library: every report
  has `to_dict()` and `to_json()` (the `Document` mixin in `kartograf.serialization`, outside
  `__all__`), and the CLI and the MCP server only print them; within `/1` changes
  are additive. New in `kartograf.__all__` (the logic of `parse`, `list-sources`,
  `list-layers` and `cache` moved from the CLI to the library):
  `describe_sheet`/`SheetInfo`, `find_sheets`/`SheetList`, `list_sources`/`SourceList`,
  `list_layers`/`LayerList`, `get_cache_info`, `get_cache_path` (does not open the
  database), `clear_cache`/`CacheInfo`, `describe_store`/`StoreOverview`,
  `list_store_entries`/`StoreEntries`, `read_store_sidecar`/`StoreSidecar`,
  `ErrorReport`/`error_report`.

- Stable error codes with a hint ([ADR-046](DECISIONS.md#adr-046-interface-for-ai-agents-json-documents-error-codes-command-catalog-and-mcp-server)): every `KartografError` has
  `code` (snake_case, unique), `exit_code`, `hint` and `DETAIL_FIELDS`/
  `details()`; `ValidationError` carries `option`, `options` and `allowed` (the name of the
  API argument, not a flag); the new class `UsageError` (subclass of `ValidationError`,
  attribute `command`) is incorrect use of a command; `OSError` (missing, permissions,
  detached share) has the new code `io_error`, and `KeyboardInterrupt` and other exceptions
  `interrupted` and `internal_error` (built by `error_report`). `hint` contains the
  allowed values and a command example from the catalog, and for an error with `options` (e.g. missing
  area) the flags of those options and an example; a plan of another store is a `ValidationError` with
  `option="plan"`. One table of exit codes
  and errors: [USAGE](USAGE.md) 9.3 (`tests/test_docs_tables.py` checks that it is equal to the
  catalog). The attributes are additive: `except ValidationError` also catches
  `UsageError`, constructors accept new arguments as keyword-only.

- Command catalog ([ADR-046](DECISIONS.md#adr-046-interface-for-ai-agents-json-documents-error-codes-command-catalog-and-mcp-server)): `kartograf catalog [GROUP [COMMAND]] [--params]
  [--json]` and `get_catalog(group=, command=, params=, tables=)`
  (`kartograf-catalog/1`): groups, products, commands, parameters (flag, API
  argument, kind, requirement, allowed values, dependencies), constraints and
  examples; by default a concise overview (approx. 7.6 thousand characters), the rest on
  request (group, command, `--params`, `tables=True`). `data_commands()` returns
  12 data commands; types `Catalog`, `CommandInfo`, `ParamInfo`; `CommandInfo.check_tool`
  (`full` view) indicates the MCP tool that checks the command (`check_updates` or
  `project_check_updates`). The catalog is
  the single source of truth: the declarations in `kartograf/catalog/commands/` produce
  the CLI parser, the project data command options and the MCP tool schemas, and the contract
  tests check the consistency of flags, signatures, `COMMANDS` and examples.

- Command layer for Archiwista (KB-2..KB-5, [ADR-046](DECISIONS.md#adr-046-interface-for-ai-agents-json-documents-error-codes-command-catalog-and-mcp-server)): `parse_command`,
  `validate_command`, `format_command`, `run_command`, `check_command` and
  `CommandCall` - a data command as data (options in the form of JSON of project task
  options), validation without network and writes, execution by the command function and a freshness
  check. `parse_command` also accepts a line with a leading `kartograf ` (as
  `format_command` writes it).

- MCP server `kartograf-mcp` ([ADR-046](DECISIONS.md#adr-046-interface-for-ai-agents-json-documents-error-codes-command-catalog-and-mcp-server), [USAGE](USAGE.md) 9.6): optional extra
  `kartograf[mcp]` (`mcp>=2.3.0,<3`, stdio, also `python -m kartograf.mcp_server`),
  29 tools 1:1 with the catalog commands and one `check_updates` for 12 data commands;
  the tool result is a `--json` document, `is_error` = CLI exit code != 0, input
  schemas from the catalog, absolute paths, no defaults affecting
  data (`output_dir` explicit, `bbox` with `bbox_crs`), progress via MCP notifications,
  options `--tools`, `--allow-dir` (absolute directory; a relative one ends startup with a usage error,
  code 2), `--cache-file`, `--no-cache` (a cache directory that cannot be
  created gives a warning and work without cache, as in the CLI); `tools/list` is
  approx. 28.6 thousand characters. `import kartograf` and the CLI do not require `mcp`; `dev` includes
  `mcp`.

- Files for agents ([ADR-046](DECISIONS.md#adr-046-interface-for-ai-agents-json-documents-error-codes-command-catalog-and-mcp-server)): `kartograf/py.typed` (PEP 561, `Typing :: Typed`;
  the consumer's `mypy` sees the library types; the whole public API (`kartograf.__all__`)
  has full, precise annotations - `PinnedTransform.transform` has overloads
  (scalars and numpy arrays), `cache` is `MetadataCache | None`, dictionaries are
  `dict[str, Any]`, and `CampaignRef.from_record` accepts the protocol
  `IndexRecord`; this is checked by `tests/test_typing_consumer.py`: `mypy --strict`
  on a consumer module and an `inspect` review), `llms.txt` (index for agents, llmstxt.org
  format), `scripts/gate.sh` (one gate command: ruff check, ruff format
  --check, mypy, offline pytest; also works from a worktree), `python -m kartograf`
  and a rule for agents from other repositories in `CLAUDE.md` (branch from `develop`,
  merges, tags and release entries left to the maintainer, review before the tag).

- Public store read API for Archiwista (KA-1..KA-6, [ADR-045](DECISIONS.md#adr-045-public-store-reading-api-for-archiwista);
  added to the prepared 0.8.0 release before tagging, [ARCHITECTURE](ARCHITECTURE.md)
  3.3.1): `list_segments` (`<product>/<variant>` segments, also
  unknown ones), `iter_store` (streaming scan of versions, both kinds of links
  and problems; `segment`, `units` - only the slots of the given units, without
  listing the segment - and `skip_versions` - known version directories without
  reading their sidecars, for an incremental scan; one sidecar read per
  file, no `stat` and without opening data files; parallel calls
  in threads), `read_sidecar` (tolerant read of older metadata
  and 0.8.0-dev keys, the data year never from the download date; error:
  `InvalidSidecarError`; a sidecar without the `schema` field written by
  `emit_sidecar` for a provider without a descriptor is accepted as in
  `read_version`; `Sidecar.unit` of a national file with a theme is
  `<country>_<theme>`, e.g. `pl_miejscowosci`, i.e. the name accepted by
  `iter_store(units=...)`), `describe_segment` (human name and source
  of the segment from the registry, `known=False` without guessing), `file_footprint`
  (native and WGS84 outline from the task bbox, sheet code, header or unit;
  network only with an explicit `network=True`; an SM5 sheet unknown to the index has no
  outline, like an unknown TERYT and KU), `link_target` (confirmation of the target
  also on SMB without stable inodes) and `pinned_transform` (an operation without
  approximations, per thread). Types `StoreEntry`, `Sidecar`, `SegmentInfo`,
  `Footprint`, `PinnedTransform` and the exception `InvalidSidecarError` are
  in `kartograf.__all__`; `StoreEntry` and `Sidecar` are unhashable. The functions do not write to the store; the consumer's cache and index
  belong to its local directory. The schema `kartograf-meta/1`
  and the layout of existing files do not change.
- Store read: parallel parts of one segment and a faster scan
  ([ADR-045](DECISIONS.md#adr-045-public-store-reading-api-for-archiwista), [ARCHITECTURE 3.3.1](ARCHITECTURE.md#331-public-store-read-access-adr-045-v080); Archiwista v0.1 measurement - the largest segment
  read by a single thread). `list_partitions(output_dir, segment, *,
  target=32)` splits a segment into disjoint parts: `"."` (segment level:
  its problems and files directly in it and in `full_sheet/`),
  `"<dir>[/<dir>...]"` (a slot and all slots under it - in the standard path,
  `full_sheet/` and `versions/`) and `"<dir>/."` (only the slot of a directory
  split further); `iter_store(..., segment=..., partition=...)`
  reads one part, and the sum of the parts is exactly the segment scan (without
  repetitions; parts in separate threads). `skip_versions` also accepts a
  mapping `version directory -> data file names`: such a directory is not
  even listed, the caller vouches for its contents (a set works as
  before). A scan without `pathlib` in the loop and with cheaper sidecar typing -
  Archiwista test store (50 thousand slots, SSD): incremental scan 12.4
  -> 6.3 s (with the mapping 5.2 s), full 20.3 -> 10.1 s, result unchanged
  with one intended exception: a `units` scan skips hidden version directories
  (`.<label>_<sha8>`) like the full scan (previously it read them).

- Store read - guarantees written down for consumers (Archiwista's remarks):
  stability of the source key (KA-8: the `dataset` key unchanged after release,
  renaming only through the reader's alias table and `dataset_key`, the provider
  in the `provider` field; [ARCHITECTURE 3.3](ARCHITECTURE.md#33-canonical-data-layout), rule 10) and thread safety
  (`file_footprint` and `pinned_transform` from a thread pool, a shared `cache`
  as a plain `dict`; docstrings, [ADR-045](DECISIONS.md#adr-045-public-store-reading-api-for-archiwista), a parallel-use test).

- `Info:` before slow services (live test 2026-10-16): a PL NMT/NMPT cutout
  from several WCS requests gives an estimated time (`CUTOUT_SIZE`:
  `... 16 zapytan WCS GUGiK pobieranych po kolei - ok. 7-11 min (25-40 s
  na zapytanie wg pomiaru)`, constant `WCS_REQUEST_SECONDS`), a PRNG
  area request (`names download --product geographic|world`) - the measured
  OGC API response time (`SLOW_SOURCE`, `FeatureBBoxParams.response_note`).
- UX review 0.8.0, input values: `--country`, `--format`,
  `--vertical-crs` and CRS codes (`--bbox-crs`, `--horizontal-crs`, `BBox`
  CRS) in any letter case (`--country PL`, `--format shp`,
  `--vertical-crs evrf2007`/`bpv`, `epsg:2180`) - the CLI and the library (data commands
  and functions with `bbox`) accept the registry spelling; an unknown value is
  given in the message as it was entered. `geodesy download --network`
  in per-country syntax like `--level` (`pl=horizontal,cz=gnss`; API `network=
  {"pl": ..., "cz": ...}`, manifest: a string or an object per country). A
  single-country source option (`maps --sheet-system sjtsk|etrs89`, ZTM CZ) applies
  under `--country auto` to the part of that country; for the other country alone it is
  an error naming the country that has it (previously "not applicable" also for an
  area near the border that could not be downloaded). What to do: nothing.
- Collection progress: `download_collection(on_progress=)` and a progress bar
  (like the sheet list: `>` before the transfer, `+` downloaded, `o` local, `x`
  error) in `boundaries`, `cadastre`, `models3d`, `hydro`, `names`, `maps`
  and `geodesy download`, in the `landcover` collection sources (ZABAGED, BDOO,
  Data50, Data250) and NMT 100 m files - for a task with many
  units (one unit: a status line and a `Warning` with the size of a
  large file); `-q` hides the bar. The project passes progress to collection
  tasks.
- Documentation: [USAGE 2](USAGE.md#2-python-library) - a table of all `Notice` codes (code, level,
  when, commands); `sheet_list` (`download_data`, header on stdout)
  and `unit_list` (collections, also map sheets and control network archives) described
  as two printouts of the same list of units.
- 3D mesh, trees, geodetic control networks and quasi-geoids ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd)): `models3d download
  --product mesh` (GUGiK city mesh models: tiles of the WFS index of the area,
  ZIP OBJ+MTL+JPG 1:1
  in `models3d/pl_mesh/<zone>/<record file>.zip`, CRS from the record,
  heights EPSG:9651, label = date and report number of the work, signal
  `index` in `--check-updates`; tile = record file, `--year` filters
  records) and `--product trees` (CityGML LoD1 2023 trees, county package
  0.3-25 GB, a `Warning` with the size before the transfer). New group `geodesy`
  (`download`, `list-sources`): `--product control --network ...` - PL control networks
  (WFS of the `horizontal`, `vertical`, `gravity`, `magnetic` networks to the GPKG of the
  area; county packages of the horizontal and vertical network `--teryt`;
  archives of 1:100 000 sheets `archive-1942`, `archive-kronsztadt60`) and CZ
  (Bodove pole: `gnss`, `horizontal`, `densification`,
  `horizontal-detailed`, `vertical`, `vertical-detailed`, `gravity`; a network
  = the sum of its layers), `--product geoid --whole-country` - PL-geoid2021 (TXT
  1:1) and QGZU-2013 (ZIP from the ATOM feed, release from the feed). Manifest entry
  of `geodesy download` (`network`, `whole_country`). An option value available
  only in another selection names that selection (`--teryt` with `--network gravity`),
  and a PL+CZ task without `--network` gives the values of both countries and the common ones.
  Examples: [USAGE 1.11](USAGE.md#111-3d-mesh-trees-geodetic-control-networks-and-quasi-geoids).
- Collection area limit ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd) erratum 3): an area (`--bbox`/`--sheet`/
  `--geometry`) in `boundaries`, `cadastre`, `models3d`, `hydro`, `names`,
  `maps`, `geodesy`, in the `landcover` collection sources (ZABAGED, BDOO,
  Data50, Data250) and NMT 100 m that would download more than 100 files or
  more than 10 GB (sum of `HEAD`/lengths from the ATOM feed; above 100 files -
  an estimate from 5 files) ends with `Error:`/`ValidationError` before the
  first transfer, with the file count, the size and a hint: narrow the
  area, choose a unit (`--teryt`, `--ku` - no limit) or execute a
  plan with a part of the items (`--check-updates --plan PLIK`, then `--upgrade
  --plan PLIK`). Files without a local version are counted (`--force`:
  all, `--upgrade --plan`: the plan items); there is no bypass option.
- BDOO, Data50 and Data250 ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd)): three `landcover download
  --product` products.
  `bdoo` (BDOO GUGiK, 1:250 000): a voivodeship (Polish województwo) GML package per
  vintage (`--year` required: 2015, 2021-2026; `--teryt` 2 digits, a county code =
  `Error:` with the hint `--teryt <woj>`; an area `--bbox`/`--sheet`/
  `--geometry` = the voivodeship packages of its counties from PRG, `Info` with a list,
  a voivodeship without a package in `failed`, `--workers`, a summary line)
  saved 1:1 in `landcover/pl_bdoo_<year>/teryt/<woj>.zip` with a
  vintage label; `--layers` (classes of the vintage, `landcover list-layers --product
  bdoo`) saves a ZIP of `__OT_<CODE>_<type>` files of the selected classes (members
  byte for byte, `pl_bdoo_<year>_<classes>`), a class without a file in the package = `Info`
  `classes_absent` (new `Notice` code), all missing = a voivodeship error,
  a class outside the vintage = `Error:`. `data50` and `data250` (CUZK): an area =
  one GeoPackage of all feature layers of the REST service (69 and 116)
  in EPSG:5514, `--whole-country --horizontal-crs EPSG:5514|EPSG:3045` =
  a national SHP ZIP from the ATOM feed 1:1 (release from the feed, size in `Warning`
  before the transfer). Engines: `PackageVariant.classes`,
  `UnitPackageParams.class_pattern`; the area of a product with voivodeship packages only
  gives the voivodeship packages of the area. Examples:
  [USAGE 1.5](USAGE.md#15-land-cover-soils-hsg-cache) and 1.9.
- PRG addresses and special boundaries, RCN, geomorphology and the CZ cadastral map
  ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd)): the `boundaries` and `cadastre` groups get
  the products `boundaries download --product addresses|special|geomorphology`
  and `cadastre download --product map --country cz|prices`, the flags
  `--format` (national files and cadastral map formats) and `--ku`
  (6 digits, CZ only). PRG addresses: points and streets of the area (GPKG EPSG:2180),
  a county SHP package (`--teryt` 4 digits) or a national file
  (`--whole-country --format SHP|GML`). PRG special boundaries: 44 kinds
  from OGC API PRG (GPKG OGC:CRS84) or a national SHP/GML file; census districts
  (`GranicaObwoduSpisowego`) are not in the area result - `Info`
  (`AREA_OMITTED`) points to the national file. CZ geomorphology: units
  of the `--level` level (`subprovincie`...`cast`). RCN: a county or
  voivodeship export (GPKG with three layers, unpacked from the ZIP locally,
  layer check). CZ cadastral map: a KU package in SHP, DXF, DGN or VFK
  (KU of the area from RUIAN; HTTP signal); VKM outside 0.8.0. Project manifest
  tasks for both groups accept `format` and `ku`. Examples:
  [USAGE 1.8](USAGE.md#18-boundaries-cadastre-3d-building-models-and-the-bdot10k-archive) and 1.9.
- Geographic names and topographic maps ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd)): the groups `kartograf
  names` and `kartograf maps` with
  `download`/`list-sources`, the shared library function
  `download_collection`/`check_collection` and project manifest tasks.
  `names --product geographic --country pl` downloads PRNG RP as an area
  GPKG OGC:CRS84 (OGC API Features; large pages, timeout 180 s) or two
  national GML/SHP/XLSX ZIPs; `--product world --country pl` allows downloading
  Polish names of the world also outside Poland (an area and one national file).
  CUZK Geonames (`geographic --country cz`) provides 25 area layers in
  EPSG:5514 or a national GPKG/FGDB ZIP in EPSG:5514/3045 from the ATOM feed
  (release from `updated`, `metadata` signal). Areas have no cheap signal.
  `maps --product topographic --country pl` downloads ready BDOT10k
  visualisation sheets at scales 1:10000/25000/50000/100000 as TIFF or
  PDF (the `Stan bazy` date from the index as a signal); `--country cz` downloads ZTM
  at six scales, in the S-JTSK or ETRS89 sheet system recognised
  from the sheet code, and in TIFF/PDF formats (S-JTSK also DGN/SHP; formats other than
  PDF are ZIPs). ZTM sheets have an HTTP signal; the sidecar has the variant CRS
  EPSG:5514 or EPSG:3045. Separate store segments `data/names/`,
  `data/maps/`; examples: [USAGE 1.10](USAGE.md#110-geographic-names-and-topographic-maps).
- ZABAGED contours from CUZK ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd)) in `elevation
  download --product contours --country cz --format SHP|DGN` (`--sheet`
  of an SM5 sheet, `--bbox`/`--geometry` = the SM5 sheets of the area from the index
  `KladyMapovychListu`): the sheet ZIP from openzu saved 1:1 (without
  unpacking or conversion; members and CRC checked before the version is written)
  in `contours/cz_zabaged_shp|dgn/<hierarchy SM5>/<sheet_code>.zip`, a sidecar
  with the list of ZIP members, `mapname`/`cz_share` from the index and `extra.http`;
  `http` signal (local version after a single `HEAD`, `--check-updates` without
  download, `cz_sheet` plan track). Descriptors
  `cz.cuzk.zabaged_contours_shp` and `cz.cuzk.zabaged_contours_dgn` (one
  format = one descriptor, like the GUGiK archives); `--format` required,
  `--vertical-crs` only `Bpv` (can be omitted); `--resolution`, `--cutout`,
  `--horizontal-crs`, `--sheet-system`, `--scale`, year and flight flags =
  `Error:` ("warstwice to arkusze SM5 (wektor) ..."); tile TM33 = `Error:`.
  `--country auto` for a single-country product narrows the area to that country
  (`Info:` `auto_narrowed_to_cz`/`auto_narrowed_to_pl`, as in collections;
  this also applies to intensity, true orthophoto and oblique orthophoto, previously `Error:`),
  and `--country pl` with contours is an `Error:` "... dostepny tylko dla CZ".
  The `--format` error text with another product mentions `contours (CZ)`.
- GUGiK images ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd)): three products
  in `imagery download` on the orthophoto sheet track (campaigns, versions,
  `--year`/`--all-campaigns`, `index` signal): `--product intensity`
  (LIDAR intensity images, `pl.gugik.intensity`, PL-1992 and PL-2000 sheets,
  `intensity/pl_<crs>/...`), `--product true-orto` (true
  orthophoto of selected cities, `pl.gugik.true_orto`, 8-member PL-1992 sheets in
  `true-orto/pl_1992/...`; `--cutout --horizontal-crs EPSG:2180
  --resolution 0.05m|0.1m|0.25m|0.5m|1m` = a cutout from WCS `True_Orthoimagery`
  in `true-orto/pl_1992_<pixel>/bbox/`, without `--coverage`) and `--product
  oblique-orto` (oblique orthophoto, `pl.gugik.oblique_orto`, PL-2000
  sheets; a sheet is four direction files `<sheet_code>_n|e|s|w.tif`
  in `oblique-orto/pl_2000/...`, a new flag `--direction n,e,s,w` /
  `direction=` in `download_data`/`check_data`, without the flag all
  four). A product with a single sheet system (true orto, oblique orto) may
  omit `--sheet-system`; `--full-sheet` only for oblique orto (the intensity
  and true orto records do not declare a full sheet). Image sheet indexes
  are described by the new channel parameter `SheetIndexParams` (layers, sheet
  systems, directions, extent); one provider `GugikImageProvider`
  (`GugikOrtoProvider` = orthophoto with colour variants). Project manifest:
  the `direction` option of the `imagery download` task. Result lines
  and `--check-updates` of a unit with several files (oblique orto directions,
  CZ orthophoto files) give the file name (`7.125.11.08_n.tif: aktualne
  ...`, `CTES96.TM33N.jgw`); `elevation availability --product` accepts
  only `nmt`, `nmpt`, `laz` (contours and NMT 100 m are outside the report).
- GUGiK NMT 100 m ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd) D10; `pl.gugik.nmt_100m`, a registry variant without
  vertical CRS):
  `elevation download --product nmt --resolution 100m --bbox ... --country pl`
  (also `--sheet`, `--geometry`) downloads the voivodeship files of the area (by PRG)
  from the GUGiK ATOM feed to `nmt/pl_1992_100m/teryt/<woj>.zip` - a ZIP with an
  XYZ file 1:1, version = the `updated` date of the feed entry (`metadata` signal:
  `--check-updates` reads only the feeds), a sidecar with `vertical_crs: null`,
  `extra.vertical_crs_note` ("GUGiK nie deklaruje ukladu wysokosci ...")
  and `extra.source` (service feed, dataset feed, voivodeship code, URL,
  `length`). `--format` can be omitted (`XYZ` - the only value);
  `--vertical-crs`, `--sheet-system`, `--scale`, year and flight flags,
  `--full-sheet`, `--cutout`, `--horizontal-crs`, `--min-density`
  and `--country cz` = `Error:` before the network. The `atom_files` engine gets
  the `woj` group in `AtomFilesParams.entry_pattern` (voivodeship units
  of the area) and `force_https` (`http://` links of GUGiK feeds downloaded over
  `https` of the same host).
- 8-member PL-1992 sheet codes ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd) D10)
  in `SheetParser` (quarters of a 7-member sheet, numbering 1-4 as above:
  `N-34-50-A-c-3-2-3`; Kartograf label `1:5000`, GUGiK: module 1:2500);
  `find_sheets_for_bbox(..., "1:5000", "1992")` gives 8-member sheet codes,
  `get_children()` of a 7-member sheet - its four quarters, new
  `series_scale(liczba_czlonow)` (GUGiK series by member count, not by
  label). `DownloadManager` expands a sheet code coarser than the provider's sheet level
  (`BaseProvider.sheet_scale`, NMT/NMPT/orto: 7 members), and downloads an
  8-member sheet code as a sheet: NMT 1 m 2019 grids published per
  quarter (1678 sheet index records) can be downloaded by `--sheet
  <8-member sheet code>` (hint `elevation availability`). The archive
  registry gets `ASCII-NMT 10m` EVRF2007 (`pl.gugik.nmt_ascii_nmt_10m`,
  215 8-member sheets; the ZIP contains points every 0.5 m, the sheet index declares
  10 m). Closes the [ADR-041](DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report) limitation (records with 8-member sheet codes are
  no longer `Info:` in the availability report).
- Collection engines ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd) D1-D9): a shared collection contract for the new
  ADR-043 products (no new products in the registry). The library functions
  `download_collection`/`check_collection`/`validate_collection_request`
  get `ku` (CZ cadastral area, 6 digits; area = KU from RUIAN), `format`,
  `scale`, `sheet_system` and `network` (values from the descriptors:
  choice of channel, e.g. one WFS service per network or one ATOM feed
  per format: `FeatureBBoxParams.choice`, `AtomFilesParams.choice`; or
  of a package variant). New units of the engine `unit_package`: sheets
  (PL-1992 series by the member count of the sheet code or the CUZK
  index layer `KladyMapovychListu` in the sheet code hierarchy), tiles
  from WFS records (latest record, `year` as a filter, CRS directory
  `1992/` or `2000/<zone>/`), KU (`ku/<code>`) and national file topics
  (`country/pl_<topic>`); file address from a template (`{sheet}`,
  `{ku}`, `{theme}`) or from an index record (GetFeatureInfo of the link
  table, `transport/index_records.py`); non-ZIP files (`file_kind` TIFF,
  PDF, TXT) checked by content. The `index` signal compares the record
  label (e.g. the database state date) with the local version without
  downloading; exactly the channel with a record index has it. Channels
  of one kind (a service per network) may share a capability if they
  declare the same CRSs (sidecar). `feature_bbox` supports OGC API Features
  (CRS84, pages by `next`, check of `numberMatched`/`numberReturned`)
  with a separate channel time limit (`FeatureBBoxParams.timeout`; the
  GUGiK OGC API PRNG responds in 78-95 s per page). A file above 100
  MiB (a package or a collection unit file, an ATOM unit file, a GUGiK
  image sheet and orthophoto) gets the `Notice` `DOWNLOAD_SIZE` with
  the size (from `HEAD` or the ATOM feed) before its download (national
  file: `WHOLE_COUNTRY_SIZE`); therefore there is one `HEAD` request
  before every package download, including the products of plans C/D.
- The `hydro` group (plan D, [ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D16): `kartograf hydro download --product
  network --country cz` - the CUZK HY-NET water network. An area (`--bbox`/
  `--geometry`) = one GeoPackage in EPSG:5514
  (`hydro/cz_hynet/bbox/<coords>.gpkg`) with 2 layers: `WatercourseLink`
  (watercourse segments) and `HydroNode` (nodes); `WatercourseSeparatedCrossing`
  is not an area layer (no geometry in GML, GeoServer returns `hits` 0 for BBOX
  despite objects), crossings are in the national file - an `Info` (`AREA_OMITTED`)
  of every area download reminds of this.
  `--whole-country --country cz` = `hydro/cz_hynet_gpkg/country/cz.zip`
  (GeoPackage in EPSG:3045, approx. 194 MB, `http` signal); `hydro
  list-sources`; library `download_collection(product="network", ...)`.
- ZABAGED in `landcover download --product zabaged` ([ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D15): area =
  GeoPackage EPSG:5514 with 22 land cover and water layers
  (`landcover/cz_zabaged/bbox/<coords>.gpkg`; list: `landcover list-layers
  --product zabaged`), without converting classes to BDOT10k codes;
  `--whole-country --horizontal-crs EPSG:5514|EPSG:3045` = a national ZIP
  from the ATOM feed 1:1 (`landcover/cz_zabaged_gpkg_<epsg>/country/cz.zip`,
  5.8/6.7 GB, label = release date, `metadata` signal; layers under
  CUZK names, different from the area result - an `Info` `AREA_OMITTED` on
  every area download points to the national file). Library:
  `download_landcover(product="zabaged", output_dir=..., ...)`.
- RUIAN in `boundaries download --product admin --country cz|auto`
  ([ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D17): `--level kraj|okres|obec|katastralni-uzemi` ->
  `boundaries/cz_ruian_<level>/bbox/<coords>.gpkg` (EPSG:5514);
  `--whole-country --country cz` -> `boundaries/cz_ruian_shp/country/cz.zip`
  (SHP, approx. 253 MB, `http`); under `auto` the level per country
  (`--level pl=gmina,cz=obec`, API `level={"pl": "gmina", "cz": "obec"}`)
  produces separate PRG and RUIAN files.
- Czechia orthophoto in `imagery download --product orto --country cz` ([ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data)
  D13): SM5 sheet (`--sheet CTES96`, `AS91`) or an area (SM5 sheets
  from the CUZK index) -> four CUZK ZIP files 1:1 in
  `orto/cz_sjtsk/<hierarchy SM5>/`: `<sheet_code>.jpg`, `.jgw` (EPSG:5514),
  `.TM33N.jgw` (EPSG:3045), `.TM34N.jgw` (EPSG:3046); JPEG sidecar with
  `extra.world_files`; current vintage only (archival CUZK orthophoto
  is paid); release from the ATOM feed (`metadata`, label
  `<year>_<updated>`, e.g. `2024_2025-02-06`). Library:
  `download_cz_orto_sheet`/`check_cz_orto_sheet` (`CzOrtoResult`), plan
  track `cz_orto`.
- PL orthophoto cutout in the store ([ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D14): `imagery download
  --product orto --country pl --bbox|--geometry --cutout --horizontal-crs
  EPSG:2180 --coverage standard|high --resolution 0.1m|0.25m|0.5m|1m` ->
  `orto/pl_1992_<coverage>_<res>/bbox/<coords>.tif` (RGB from GUGiK WCS, without
  resampling, pixel-aligned and verified grid, chunks up to
  200 x 200 m, signal `none`; a cutout that is entirely 0,0,0, e.g. `high` outside
  the 10 cm areas, is an `Error:` without a version). Library:
  `download_image_cutout`/`check_image_cutout(..., product="orto",
  coverage=, resolution=)` (`ImageCutoutResult`; the same pair for true
  orto), `download_data(..., coverage=)`.
- Engine `atom_files` ([ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D12, `kartograf/transport/atom.py`):
  files referenced by the CUZK ATOM feed (service feed -> dataset feed -> file),
  release from `updated`, feed index in the metadata cache (`atom_cache`
  with `ETag`, TTL 7 days, conditional GET on `--upgrade`/`--check-updates`,
  one refresh on a missing key or a 404 of the dataset feed).
- NMT/NMPT PL ([ADR-041](DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report), plan A): NMT grids 0.15m, 0.5m, 0.6m and 10m and
  NMPT 0.5m and 0.6m (full list: `kartograf elevation list-sources`);
  GUGiK archives (`--format` XYZ, ASCII-NMT, TBD, TIN, TTN, GRD, DXF, DGN)
  downloaded 1:1 as source files with a sidecar and versions (without conversion,
  cutout or mosaic; the archive sheets for an area are determined by the sheet index).
  Availability report `kartograf elevation availability` /
  `check_availability` (`AvailabilityReport`, `AvailabilityCombination`,
  `AvailabilityArea`, JSON `kartograf-availability/1`): for which years,
  CRSs, resolutions, vertical CRSs and formats the area has a complete set
  of full NMT/NMPT sheets or LAZ tiles according to the WFS sheet index and the PRG land mask,
  without downloading data; download hint without `--output` (also
  after `kartograf project add NAME`). The hint does not plan a sheet without
  a combination record: when the area grid or the descendants of the sheet code have such
  a sheet (across the border - plan B E2E at Cieszyn, sea, missing year
  record), instead of an area command there is one `--sheet` per sheet
  with a record (previously `--check-updates` from the hint ended with `Brak
  danych` and exit code 1); the PL footer gives at most 5 commands and the count of
  the remaining ones, like CZ. Description: [`docs/USAGE.md` 1.1](USAGE.md#11-nmt-nmpt-orthophoto-laz-poland) and 1.7.
  The project task `elevation download` stores the `format` option.
- Czechia in `elevation` (plan B, [ADR-041](DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report)): NMPT CZ - DMP OK 0.5m (SM5
  sheet and TM33 tile from CUZK files, cutout from ImageServer) and DMP 1G 2m (TM33
  tile and cutout from ImageServer); TM33 tiles DMR 4G/DMP OK in EVRF2007 as
  ready-made ETRS89 files (EPSG:3045, without transformation); CZ LAZ point clouds
  of four models: `--product laz --model dmr5g|dmr4g|dmp1g|dmpok` (API
  `model=`), `--vertical-crs Bpv` = SM5 sheets (EPSG:5514), `EVRF2007` =
  TM33 tiles (EPSG:3045), sheet code or area (sheets from the index
  `KladyMapovychListu`), `.laz` file 1:1 from the ZIP in
  `laz/cz_<model>_<vcrs>/`, signal `http`, plan track `cz_laz`.
  `--country auto` with LAZ downloads PL tiles and CZ sheets with a shared
  `extra.parent_request`; `--year`/`--min-year`/`--max-year`,
  `--all-campaigns` and `--min-density` then narrow the task to PL
  (`Info:`). Report `elevation availability --country cz|auto` /
  `check_availability(country="cz"|"auto")`: CZ combinations (model x
  `S-JTSK`/`ETRS89-TM33`) from the index sheets and one `HEAD` per file
  (publication date, size; without flight years and without downloading files),
  404 = sheet without a file, any other failure = error; `Notice` `cz_service_only`
  (DMR 5G, DMP 1G without sheet files), `AVAILABILITY_COUNTRIES` = `pl`,
  `cz`, `auto`, an unchecked `auto` part = `CHECK_FAILED` and `ok=False`
  (CLI exit code 1). Library: `CuzkRasterProvider`, `create_cz_raster_provider`,
  `CuzkLazProvider`, `download_cz_laz`/`check_cz_laz`, `CzLazResult`,
  `CzLazFailure` in `__all__`; `download_data`/`check_data(..., model=)`.
  Project: `--model` in the `elevation download` task. Description:
  [`docs/USAGE.md` 1.4](USAGE.md#14-czechia-cuzk) and 1.7.
- GUGiK boundaries, cadastre and 3D building models (catalog plan C, [ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data)):
  CLI groups `boundaries` (`--product admin`, PRG: area objects from WFS
  with the required `--level wojewodztwo|powiat|gmina|jednostka-ewidencyjna|obreb`,
  voivodeship package `--teryt <2 digits>`, national file `--whole-country`),
  `cadastre` (`--product map`, EGiB: county export `--teryt <4 digits>`
  or parcels and buildings of an area from the WFS collective service) and `models3d`
  (`--product buildings`, CityGML: `--lod 1 --year 2019|2021|2022|2024`
  or `--lod 2`, county package or county packages of an area from PRG), each
  with `download` and `list-sources`, modes `--check-updates`/`--upgrade`/
  `--force`/`--plan`, `--workers` and `-q`. Files in the versioned store:
  `<group>/<country>_<source>[_<tokens>]/{teryt/<T>|bbox/<coords>|country/<code>}`
  (e.g. `boundaries/pl_prg_gmina/bbox/<coords>.gpkg`,
  `cadastre/pl_egib_gpkg/teryt/1261.gpkg`,
  `models3d/pl_buildings_lod1_2024/teryt/1261.zip`); the area result is one
  GeoPackage in the service CRS (EPSG:2180) with full geometries,
  completeness checked by the service object count; freshness signal `none`
  (new content: `--force`). Description: [`docs/USAGE.md` 1.8](USAGE.md#18-boundaries-cadastre-3d-building-models-and-the-bdot10k-archive), [ARCHITECTURE 4.10](ARCHITECTURE.md#410-collections-unit-packages-area-objects-and-atom-feed-files-adr-042).
- BDOT10k vintage archive: `landcover download --product bdot10k --year
  2014..2025 --format GML|SHP` (state as of the beginning of the year) stores the original
  county ZIP package 1:1 in `landcover/pl_bdot10k_<format>_<year>/teryt/<T>.zip`
  with label = year; identical vintages of the same county take up space
  once (status `relabeled`, hard link, [ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D7).
- Library ([ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D10): `download_collection`/`check_collection`
  and `CollectionReport(files, failed, stale, notices, ok)` in `__all__` (=
  `boundaries`/`cadastre`/`models3d download`, plan track `collection`),
  network-free validation `kartograf.download.collections.validate_collection_request`,
  `download_landcover`/`check_landcover(year=, format="GML"|"SHP")` for the BDOT10k
  archive; `Notice` codes `unit_list` (counties of an area according to PRG),
  `whole_country_size` (size of the national file before transfer)
  and `auto_narrowed_to_cz`; channel parameters `AccessChannel.params`
  (`UnitPackageParams`, `PackageVariant`, `FeatureBBoxParams`,
  `FeatureLayer` in `kartograf.sources.descriptor`) and the descriptors
  `pl.gugik.prg`, `pl.gugik.egib`, `pl.gugik.buildings` and the channel
  `archive_unit_files` in `pl.gugik.bdot10k`. Project ([ADR-040](DECISIONS.md#adr-040-project-manifest-and-pinned-versions)): tasks
  `boundaries download`, `cadastre download` and `models3d download`.
- Project ([ADR-040](DECISIONS.md#adr-040-project-manifest-and-pinned-versions)): the `kartograf project` group (`init`, `add`, `remove`,
  `download`, `status`, `verify`) stores tasks and pinned versions
  in `kartograf-project.json` (`kartograf-project/1`). `download` restores
  missing versions only with a matching SHA-256 sum; `--check-updates`
  queries the source without downloading, `--upgrade`/`--force` explicitly re-pin
  tasks. Public API: `init_project`, `open_project`,
  `add_project_task`, `remove_project_task`, `download_project`,
  `check_project`, `get_project_status`, `verify_project` and the types
  `Project`, `ProjectTask`, `PinnedFile`, `ProjectReport`, `TaskResult`,
  `ProjectCheck`, `FileCheck`. Tasks cover every `download` command
  of the data groups and `soil hsg` with their options (among others `cutout`,
  `horizontal_crs`, `coverage`, `resolution` in `imagery download`;
  `whole_country`, `horizontal_crs` in `landcover download`).
  `project download --workers N` (API `download_project(workers=)`) downloads
  the files of each task in parallel (default as in the data command); in `project
  add` `--workers` and `soil hsg --summary` are an `Error:` (run options, not
  task options). `status`/`verify`: a task not downloaded is the line `NAZWA: nie
  pobrane (pobierz: kartograf project download NAZWA)` and exit code 1 (without
  `Error:`); hints of `kartograf project ...` commands have `--project
  KATALOG` when the project is not the current directory. Usage description:
  [`docs/USAGE.md` section 8](USAGE.md#8-interface-for-agents).
- Library ([ADR-037](DECISIONS.md#adr-037-cli-and-api-consistency)): `download_data`/`check_data` (`kartograf.download.data`)
  = the commands `kartograf elevation download` and `kartograf imagery download`:
  the whole command logic (sheet code and country, `country="auto"` with narrowing to PL
  and partial success, validation of each country before download,
  expansion of a PL area into sheets, `parent_request`) is in the library,
  result `DataReport(files, failed, stale, superseded, notices, ok)`.
  The API also has `UnitFile`, `UnitFailure`, `download_cz_sheet`/`check_cz_sheet`,
  `check_laz_area`, `get_overall_bbox`, `transform_bbox`,
  `parent_request_for`; CLI = API parity tests (`tests/test_parity.py`,
  `tests/test_parity_landcover.py`). CLI: `landcover download` and `soil hsg`
  are one library call per command, with the new flags `--bbox-crs`
  (bbox in any CRS from the list) and `--quiet` (no status line on
  stdout; `Info:`/`Warning:` on stderr remain), and `landcover download`
  also has `--layers KODY` (BDOT10k GPKG layer filter, e.g. `SWRS,PTWP`),
  `--keep-raw` (original GUGiK ZIP in the store) and `--workers N`
  (BDOT10k counties of an area in parallel, default 1).
- Input validation in the library before the network, with the same text as the CLI
  ([ADR-037](DECISIONS.md#adr-037-cli-and-api-consistency)): `download_data`/`check_data` check `product`, `country`,
  `sheet_system`, `horizontal_crs` (values as in `--help`) and bbox
  (inverted, infinite: `Nieprawidlowy bbox: ...`); bbox (coordinates
  and CRS from the `--bbox-crs` list, unknown CRS = `ValidationError`) also
  in `download_pl_cutout`/`check_pl_cutout`, `download_cz_cutout`/
  `check_cz_cutout`, `download_laz_area`/`check_laz_area`,
  `download_landcover`/`check_landcover` and `calculate_hsg`/`check_hsg`
  (a `.tif` directory is rejected as in the CLI); `resolution`/`vertical_crs`
  of a type other than text or dictionary = `ValidationError`; the TERYT code
  is also checked in `check`. Input errors
  within a part of a country are `ValidationError`, not a `failed` entry.
  The messages `nie udalo sie sprawdzic zrodla` and
  `lokalna wersja ... niesprawdzona` of land cover and HSG are library
  `Notice`s; a PL sheet used locally when the sheet index is unavailable gives
  one message; `--check-updates` under `auto` with a failure of one country
  reports an error with the country name.
- Library: `Notice(level, code, text)` in the public API and
  `kartograf.notices.NoticeSink` (collecting notices and passing them to a
  callback); notice text is limited to ASCII, the codes are stable.
- Library and CLI: `kartograf.cache.defaults.open_cache(cache, force=...)`
  shares the default metadata database `.kartograf_cache.db` in the current
  directory (`default_cache_path()`); `cache=False` skips the cache, and `force=True`
  for a passed instance uses a separate connection without changing its reads.
  Disabling the cache is reported by a `Notice` (`cache_disabled`).
- CLI `elevation download` and `imagery download`: `--check-updates
  [--plan FILE]` (report without downloading, JSON plan `kartograf-plan/1`),
  `--upgrade [--plan FILE]` (download of
  newer content; plan execution with a check that the source has not changed
  since the plan) — for every track: PL sheets, PL and CZ LAZ tiles (CZ:
  `ETag`/`Last-Modified` of the file), CZ sheets (SM5 and native TM33:
  `ETag`/`Last-Modified`), CZ and PL cutouts (without a cheap signal:
  "nie da sie sprawdzic bez pobrania"); with `--country auto` one plan
  for PL and CZ.
- CLI `landcover download`, `soil download` and `soil hsg`: `--check-updates`,
  `--upgrade`, `--force`, `--plan FILE` (plan tracks `landcover` and `hsg`);
  status `uzyta ponownie` (HSG from the same inputs, without computing).
- Library: `UpdatePlan`, `PlanItem`, `UpdateMode`, `VersionRef`,
  `VersionedFile`, `LandCoverReport`, `SoilReport`, `HsgReport` and `Edition`
  in `__all__` (internal class types without export);
  `DownloadManager.check_sheets`, `FileStorage.get_versions_root`,
  `get_versions_base`, `has_legacy_campaigns`, `UpdatePlan.merge`/`items_for`.
  `kartograf.download.fetch` provides `fetch_version`/`inspect_version`,
  `use_local`/`store_file` and the release signal `metadata`; status `reused`
  denotes HSG from the same inputs without recomputation.
- Library: `check_cz_cutout`/`check_pl_cutout` in `__all__`; channels
  `AccessChannel.update_signal`/`channel_signal`, transport
  `response_signal`, `head_signal`, `download_to(on_response=)`,
  `get_with_retry(headers=)`; sidecars `extra.version`, `extra.http`
  (SM5), `extra.edition` and status `relabeled` (the same content under a new
  label; `VersionedFile.same_as` = label of the latest identical
  version, in the CLI `(plik identyczny z <label>)`).
- E2E test 2026-10-19, library: module `kartograf.interrupt`
  (`run_parallel(work, items, *, workers, on_done=None)`, `check_stop`,
  `Stopped`, `Terminated`, `sigterm_interrupts`; `Stopped` and `Terminated`
  are subclasses of `KeyboardInterrupt`, so the same cleanup works as
  on Ctrl-C with `--workers 1`); all download pools
  (`DownloadManager`, collections, BDOT10k counties, PL and CZ LAZ tiles) go
  through `run_parallel`, and the stop-check points are the HTTP transport
  (before an attempt, between chunks, instead of the retry pause), the
  AAIGrid stream, the BDOT10k package and `commit_version`. Code `terminated` (143)
  in `ERROR_CODES` and `EXIT_CODES` (`kartograf catalog`, [USAGE](USAGE.md) 9.3,
  `llms.txt`); an additive change, 130 remains for Ctrl-C.
  `AuthProxyClient.last_error`/`credentials_problem()`,
  `notices.names_text`/`LISTED_UNITS`, `notices.NO_LAND`
  and `download.arguments.require_workers`.

#### Water management plan data of PGW Wody Polskie (ADR-059)

- `hydro download --product pgw --country pl --whole-country`
  (`download_collection(product="pgw", country="pl", whole_country=True)`): the spatial
  geodatabase of the second update of the river basin management plans (IIaPGW, 2022-2027) of
  PGW Wody Polskie, stored as published in `hydro/pl_pgw_gdb/country/pl.zip` and labelled by
  its edition, `2023-09-15`. The archive must hold the geodatabase of that edition (a member
  ending in `_ver_20230915.gdb/gdb`); the source sends no freshness signal, so `--check` says
  `unverifiable`. The sidecar names the source and the reservation of the publication
  (`license` id `PL-APGW`). The group `hydro` offers `--country pl`.
- The GeoPackage of an area: `hydro download --product pgw --country pl --bbox ...|--geometry
  ... [--layers PGW_WP,JCWPd,SIG]` (`download_collection(..., layers=[...])`) writes one
  GeoPackage in EPSG:2180, `hydro/pl_pgw[_<layers>]/bbox/<coords>.gpkg`, with the whole
  features of the spatial layers that intersect the envelope of the area (the boundary
  included), read from the national archive in the store: its local version, or one download
  into its slot (`DOWNLOAD_SIZE` before the 142 MB transfer, the area as its
  `extra.parent_request`), reported in the new `CollectionReport.inputs` (`inputs` of
  `kartograf-download/1`) and printed by the CLI before the GeoPackage. `--layers` chooses the
  feature datasets in any letter case (not given: all 25 layers; a choice is a segment token,
  `pgw-wp-sig`); every chosen layer is written, an empty one with its schema, under its
  lowercase ASCII name, the features in the order of their identifier (`OBJECTID`, kept as a
  field), and the `Info` `area_omitted` says that the 34 attribute tables stay in the archive.
  The ESRI definition of the CS92 grid of the layers is checked against EPSG:2180 and written
  as EPSG:2180 without a reprojection. The GeoPackage is labelled by the edition of the archive;
  its `extra.source_files` names the archive version, and a version written from an archive of
  the same sha256 is reused (`reused`, as `soil hsg`). `--check` gives the archive
  (`unverifiable` or `missing`) and the GeoPackage (`current` when written from the local
  archive, else `missing`); no feature in the area is a `no_coverage` failure; in a plain write
  (`-o DIR`) the archive is fetched into the staging directory and only `<coords>.gpkg` is
  written. `--layers` with `--whole-country` or `--product network` is a `validation_error`.
  The read API of the store (`describe_segment`, `iter_store`) knows the segments `hydro/pl_pgw`
  and `hydro/pl_pgw_<layers>` (`layer_groups_token` of `kartograf.sources.descriptor`).
- `kartograf.testing.build_pgw_archive(path)` and `build_pgw_store(root)` (`PgwFixture`,
  `PGW_DATASET`, `PGW_ARCHIVE_SEGMENT`, `PGW_AREA_SEGMENT`, `PGW_AREA`): a tiny archive with
  the published structure of the geodatabase (feature datasets, layers, fields, CRS definition),
  built offline with fictional features around `PGW_AREA`, and a store holding it as the command
  stores it, with the GeoPackage of `PGW_AREA` that `hydro download --layers PGW_WP` writes from
  it (`PgwFixture.area`: `hydro/pl_pgw_pgw-wp/bbox/380000_540000_390000_550000.gpkg`, the
  request of Hydrograf). `scripts/build_pgw_geodatabase.py` records that structure from the
  downloaded archive.

#### Projects move to Archiwista (ADR-057)

- `kartograf.command_for_file(sidecar)` (KB-6 of Archiwista, [ADR-057](decisions/0057-projects-move-to-archiwista.md)): the store-mode
  `CommandCall` that selects a stored file again, rebuilt read-only from its `Sidecar`, with the
  options that choose a version pinned (a PL sheet or LAZ tile: its data year and
  `all_campaigns`; height system, resolution, format, CUZK model, view direction). Files of one
  sheet, cutouts, LAZ and land cover, soil and collection files of one TERYT, KU, sheet or the
  whole country are rebuilt; files chosen by an area (also CZ), NMT 100 m voivodeship files,
  `soil hsg`, PL WCS cutouts reprojected to EPSG:5514/3045 and sidecars without a needed field
  raise the new `CommandNotRebuildableError` (`unsupported`, `details.reason`
  `command_not_rebuildable`, `details.family`, `details.field`); a field of a wrong form is
  `InvalidSidecarError` (`data_error`), whose `path` is now optional and which reports
  `details.field`.
- `kartograf.testing.make_sidecar(vertical_crs=)`: the height system of the sidecar.

#### Geometry requests by their features (ADR-058)

- GeoJSON for `--geometry` (and `geometry=` of the library and MCP): `.geojson`, and `.json`
  holding a GeoJSON FeatureCollection, Feature or geometry (other JSON - Esri JSON, TopoJSON - is
  `Not a GeoJSON ...`), read by GDAL: RFC 7946 coordinates are WGS84 longitude and latitude, a
  legacy `crs` member (GeoJSON 2008, e.g. a QGIS export) is honoured. One layer (`--layer` does
  not apply, as for SHP); a file without features is refused as an empty GPKG layer. Archiwista
  passes its area as a WGS84 GeoJSON file.

#### Nogat standard 1.0 adoption

- The message catalog `kartograf.messages` ([ADR-053](decisions/0053-message-catalog-and-english-machine-output.md)): `message(key, lang="en", **values)`
  renders a `Text(en, pl)` entry of `kartograf.messages.<area>` as a `Message`, a `str` that
  remembers its key and values (`Message.localized(lang)`, `localize`, `reason`), with counted
  nouns written `{n:plural(file|files)}` and lists written `{items:join}`. `KartografError.localized(lang)`,
  `Notice.localized(lang)`, `error_report(exc, lang=)`, `config.human_language` and the
  CLI-only option `--lang pl|en` of every command (after it `KARTOGRAF_LANG`, `NOGAT_LANG`,
  `nogat.toml`, then `pl`) follow it. `tests/unit/test_messages.py` checks every entry,
  every `message(...)` call and that no Polish literal remains outside the catalog.
- `kartograf commands guide --format agents|llms|agents-md-block` (library: `agent_guide`,
  the document `AgentGuide` = `kartograf-guide/1` with `format` and `text`) renders the guide
  for AI agents of AGI section 8 from the command catalog, the error registry and the
  templates `src/kartograf/_data/agents/*.md` (packaged); it is offline, English and the same
  in every interface (AGI-3.8, AGI-8.1, AGI-9.2). `--inject FILE` (CLI only) puts the compact
  block of `agents-md-block` (at most 60 lines, between `<!-- BEGIN kartograf -->` and
  `<!-- END kartograf -->`) into the `AGENTS.md` of a repository that uses Kartograf, the same
  way every time (AGI-8.2); `kartograf.guide.inject_block` is the text part of it. The
  command has no MCP tool, and `kartograf mcp` (AGI-3.8) is not added: `kartograf-mcp` stays
  the entry point of the server ([ADR-052](decisions/0052-command-catalog-documents-and-mcp-server.md), decision 10).
- `list_commands()`, `command_schema(command)` and the documents `CommandList` and
  `CommandCatalog` (AGI-2.1, AGI-2.4): `command_schema` takes the name of a command or its
  `operation_id` (`kartograf_<group>_<verb>`). `validate_command`, `check_command` and
  `run_command` keep `(command, options, *, output_dir)` and the twelve data commands ([ADR-052](decisions/0052-command-catalog-documents-and-mcp-server.md)).
- `kartograf sheet find`, `kartograf store overview`, `kartograf store entries` and
  `kartograf store sidecar`: the CLI of the four commands that only the API had
  (`find_sheets`, `describe_store`, `list_store_entries`, `read_store_sidecar`), so that every
  command of the catalog has a CLI form and an example call (AGI-1.2, AGI-2.2). The store reads
  take the store with `-o`/`--output` like the data commands (the data-output change renames it).
- `<group> list-sources --product PRODUCT` (the `product` argument of `list_sources` had no flag).
- The command declarations of the catalog (`kartograf.catalog.commands`) carry what AGI-2.2 and
  AGI-2.3 ask of a command and its options: English `summary`, `description`, `rules`, option
  descriptions and example titles, the Polish ones next to them in the fields ending in `_pl`
  (`--help` and the text of the CLI are unchanged), the registry `errors` a command can raise,
  its MCP `family` and `core` mark, `cardinality`, and per option `unit`, bounds, `path_role` and
  `examples`; `kartograf.catalog.meanings` gives every allowed value its English meaning and
  `kartograf.catalog.excerpts` the excerpt of each result document for the examples. Every command
  has a CLI form (`Command.cli` is gone). The catalog documents that publish them follow in the
  next step.
- `kartograf config show [--json]` (library: `get_config`, `Config`) reports the settings in
  force: `nogat.toml`, every key (`root`, `data_dir`, `cache_dir`, `lang`, `debug`) with its
  value and source, `CLMS_CREDENTIALS` as present or missing, and the store root with its size
  (hard links counted once); the document is `kartograf-config/1` ([ADR-050](decisions/0050-nogat-user-environment.md), DEV-18.6).
- Settings from `nogat.toml` (`[kartograf]`, then the shared `[nogat]`) and the variables
  `KARTOGRAF_ROOT`, `KARTOGRAF_DATA_DIR`, `KARTOGRAF_CACHE_DIR`, `KARTOGRAF_LANG`,
  `KARTOGRAF_DEBUG`, `NOGAT_DATA_DIR`, `NOGAT_CACHE_DIR`, `NOGAT_LANG` and `NOGAT_CONFIG`
  (DEV-18.1); `root` is only reported until the data-output change, and `lang` takes effect
  with the message catalogue. `.env.example` and the README list every variable and give the
  backup notes for a store (DEV-18.3, DEV-18.5).
- `ConfigError` (a `ValidationError`, reason `invalid_config`).
- `ForbiddenError` (`forbidden`, exit code 12: details `option`, `path`, `allowed`) and
  `MissingDependencyError` (`missing_dependency`, exit code 6: details `extra`, hint `uv add
  "kartograf[<extra>]"`), exported from `kartograf` and listed in the error table of [USAGE](USAGE.md) 9.3
  (ERR §2, DEV-6.5). Only the MCP server raises them.
- `kartograf-mcp --allow-writes` (the server says everything in English, AGI-9.2, so it has no
  `--lang`); `scripts/generate_output_schema.py` and the generated module
  `kartograf._output_schema`; the gate test of AGI-5.13 (the server over stdio with the SDK
  client: names, annotations, schemas, budgets, cold start under 5 seconds, a read-only call, a
  validation error with the code and the hint).
- `UnitFailure.code` and `UnitFailure.reason` (the registry code and `details.reason` a
  failed unit stands for: `no_coverage` and `year_out_of_range` are `no_data`, `download`
  and `country` are `source_unavailable`; `kartograf.download.data.FAILURE_CODES`),
  `PlanItem.store_path` (the path of a position below the store, the subject of a plan
  line) and the public `kartograf.download.data.failure_kind`.
- `kartograf.envelope` (`CommandResult`, `ResultItem`, `wrap`, `outcome_of`, `exit_code_of`):
  the status and the units of each document with a verdict; `TaskResult.code` and `.reason`
  (the registry code of a failed task of `download_project`) and `kartograf._errors.OUTCOMES`
  with `OUTCOME_MEANINGS` (the exit codes 10 and 11 are in the table of [USAGE](USAGE.md) 9.3).

- `kartograf.testing`: `build_fixture_store`, `build_project` and `make_sidecar`
  build offline fixtures of the store, the project manifest and the
  `kartograf-meta/1` sidecar with the real writers (DEV-10.6).
- The Nogat gate (`scripts/gate.sh`, `scripts/check-commits.sh`), CI, live-test
  and Dependabot workflows (DEV-7.6, DEV-7.7, DEV-13.6).
- `schemas/nogat/` (copies of the Nogat error registry and agent schemas) and
  the generated module `kartograf._errors` (ERR-3).
- `KartografError.reason` (class attribute, reported as `details.reason`) and
  `ErrorCodeInfo.reason` in the catalog tables.
- `scripts/generate_docs.py` writes the exit code and error code tables, the table of the MCP
  tools and the instructions of the server in [`docs/USAGE.md`](USAGE.md) 9.3 and 9.6 from the code
  (DOC-9.4); a contract test checks them.

### Changed

- `marker.STORE_MARKERS` recognises the store of Obserwator (formerly IMGWTools) by
  `obserwator-store.json` instead of `imgw-store.json`, following the producer's rename in its
  v3.0.0 (decision of 2026-11-03, admitted by the freeze as an API break of a producer).
- Documentation: audit against the code of `develop` of 2026-11-14 (admitted despite the
  freeze). `CLAUDE.md`, `.env.example`, [`docs/ARCHITECTURE.md`](ARCHITECTURE.md),
  [`docs/USAGE.md`](USAGE.md), [`docs/SCOPE.md`](SCOPE.md) and [`docs/PRD.md`](PRD.md) no longer name removed
  or moved code, flags, files or counts as current (39 leaf commands, 34 MCP tools, 16
  documents; the Python API lists equal `kartograf.__all__`; exit codes 10 and 11 of failed
  units); `KARTOGRAF_ROOT` is the store of a command without a target; the branches of PGW,
  the CI fixes and the dead-code cleanup are merged. `CLAUDE.md` lists the deviations from
  Nogat DEV-12.2, DEV-12.4 to DEV-12.9 (no `nogat-log/1` files) and DEV-20 (no provider lines
  G, SG, Z). [`docs/DECISIONS.md`](DECISIONS.md): [ADR-020](DECISIONS.md#adr-020-validating-wms-layers-via-getcapabilities) erratum 5 (the removed `_get_opendata_url`), [ADR-059](decisions/0059-pgw-water-management-plan-data.md)
  erratum 1 (Nogat 1.0), index rows of [ADR-037](DECISIONS.md#adr-037-cli-and-api-consistency), [ADR-040](DECISIONS.md#adr-040-project-manifest-and-pinned-versions) and [ADR-052](decisions/0052-command-catalog-documents-and-mcp-server.md) completed.
- Documentation: release preparation of 2026-11-15 (Kartograf joins the first joint release
  of the ecosystem). The CI run of `develop` is green on every platform, as step (a) of the
  release required, and the module docstring of `kartograf._version`
  gives the build identifier in the form it has (`0.8.0.dev0+c9afdd3f`, not `0.7.0-dev+...`).
- Documentation: release closure of 2026-11-16. `CLAUDE.md` records that
  0.8.0 is closed until the tag (only the release commit), the admission of PGW and the
  size-probe fixes into 0.8.0, the release steps in the order of the joint release and the known
  defects deferred to the next release (Nogat `candidate-5` C1, C5 and the scenario test of
  2026-11-15/16); `README.md` and [`docs/USAGE.md`](USAGE.md) install the release by its tag `v0.8.0`.
- Documentation: check against the Nogat documentation standard (2026-11-16). This
  `[Unreleased]` section has one each of Added, Changed, Removed and Fixed, with the themes
  (Windows and macOS portability, PGW, projects, geometry requests, Nogat adoption, data output)
  as subsections and their breaking entries under **Breaking** (DOC-7.1); the README MCP
  snippets start the server of the tag `v0.8.0` as the Install lines do and the error table
  lists five codes (DOC-2.1).
- One cached GUGiK index answer for the availability report and the downloads ([ADR-056](decisions/0056-shared-index-answers-and-refresh-ttl.md)): the
  report keeps the WFS answer of its area as the XML of its features (a cache written before
  is a miss, so the first report asks again once) and the yearly types under
  `wfs-types|<endpoint>`; the NMT/NMPT sheet download reads the types and the records of a
  sheet the area holds from them, the archive sheets those of an area inside it, the LAZ tiles
  those of the same area - the default download mode within the TTL, a check within the
  cache's `refresh_ttl_seconds`. A record read from a cached answer writes no entry of its own.
  The check of the 34 hints of the recorded Kraków NMT, NMPT and LAZ reports asked 288 requests;
  with the report's answers it asks none and plans the same positions.
- New runtime dependency `shapely>=2.1` ([ADR-055](decisions/0055-pl2000-zones-by-powiat.md)): the PL-2000 zone areas of the sheet search.
- AI agent interface ([ADR-046](DECISIONS.md#adr-046-interface-for-ai-agents-json-documents-error-codes-command-catalog-and-mcp-server)), changes to existing APIs and behaviours:
  `calculate_hsg(..., summary=False)` and `HsgReport.summary` (HSG statistics after
  the calculation); `--summary` calls the API instead of `hsg_statistics` in the CLI (text
  unchanged, `soil hsg --json --summary` returns `summary` in the document).
  `TaskDownload.__call__` (`project/commands.py`) receives `plan`, and
  `TaskCommand.options` comes from the catalog: in new manifests the option keys
  follow declaration order (e.g. `country` right after `product`), and saving a task
  rewrites an older manifest in that order as well. CLI handlers do not pass
  unset flags (`None`, `False`) to library functions (their
  default values apply); empty `--bbox ''` and `--geometry ''` are an input error (code 2),
  as in `parse_command` and `project add` (previously ignored); `parse` reports the error
  before printing the sheet code; `project add` reports task command syntax errors as
  `UsageError` (`Error: ...`, code 2, no `usage:` block); `cache path` in text
  mode prints only the path without opening the database, and `cache path --json` is
  `kartograf-cache/1` with `action: "path"`. The `list-sources` and `list-layers` tables
  and the `parse` output are rendered from library documents, with no text changes.
  What to do: tests that replace library functions and read their `kwargs`
  must account for the absence of unset flags; a new command is a declaration in the catalog
  (STANDARDS 17.2).

- One naming convention for source keys and `data/` directories (UX review
  UX-35..40, [ADR-044](DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions) D7, [ARCHITECTURE 3.3](ARCHITECTURE.md#33-canonical-data-layout) rule 10; enforced by the registry test
  `TestNamingConvention`): key `<country>.<provider>.<name>`
  made of whole words, `data/` path, directory = `--product` in `elevation`
  and `imagery`, segment `<country>_<tokens>` (`_` between tokens, `-` within a
  multi-word token, `.` in a number), PL CRS `1992`/`2000` and the PL-2000 zone
  as a directory named after its number, sheet always in the sheet code hierarchy. Products new
  in 0.8.0 were named according to it before the release; segments and keys from releases
  <= 0.7.2 are unchanged. Changed relative to the development version of 0.8.0:
  keys `pl.gugik.true_orto` (was `orto_true`), `pl.gugik.oblique_orto`
  (`orto_oblique`), `pl.gugik.buildings` (`buildings_3d`), `pl.gugik.mesh`
  (`mesh_3d`), `pl.gugik.trees` (`trees_3d`), `pl.gugik.control`
  (`prpog`), `pl.gugik.geoid2021` (`quasigeoid`), `cz.cuzk.hynet`
  (`hy_net`), `cz.cuzk.orto` (`ortofoto`), `cz.cuzk.control`
  (`survey_control`), `cz.cuzk.qgzu2013` (`qgzu`); directories
  `true-orto/pl_<crs>/` (was `orto/pl_<crs>_true/`, cutout
  `true-orto/pl_1992_<pixel>/`), `oblique-orto/pl_2000/`
  (`orto/pl_2000_oblique/`), `cadastre/cz_cadastral-map_<format>/`
  (`cz_km_<format>`), `geodesy/pl_control_<network>_xls/` (`_package`),
  `geodesy/cz_qgzu2013_bpv/` (`cz_qgzu2013`); mesh tile
  `models3d/pl_mesh/2000/7/` (`s7/`) and `.../1992/` (`pl1992/`), ZTM sheet
  `maps/cz_ztm_<scale>_<crs>_<format>/0510/D/11/0510-D-11.zip` (was
  flat in the segment), topic of the country file `country/pl_miejscowosci.zip`
  (`pl-miejscowosci.zip`). `--output` in `imagery` describes the product directory.
  What to do: data downloaded by the development version under the old names is not
  migrated - the next download goes to the new directories (delete the old ones
  manually); code reading the sidecar `dataset` or registry keys uses the
  new keys.
- Plan D ([ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D13-D17): `imagery download --country` accepts `cz`
  (CZ orthophoto), `boundaries download --country` - `cz` and `auto` (RUIAN),
  `--level` in per-country syntax (`pl=gmina,cz=obec`; one parser definition
  with `--resolution`/`--vertical-crs` in `cli/_args.py`). Name of the descriptor
  `pl.gugik.orto`: `Ortofotomapa (arkusze wg kampanii; wycinek WCS
  Standard i High)` (the `dataset` key is unchanged). `AccessChannel.params`
  has two new types: `AtomFilesParams` and `WcsCutoutParams`.
- The lists of `elevation`/`imagery` products and `landcover` sources
  were moved from the CLI parsers to the library (`download/options.py`,
  `landcover/manager.py`): CLI groups and the project manifest use
  the same choices (internal change).
- New runtime dependency `pyogrio>=0.10` (vector GDAL; a wheel with its own
  GDAL, approx. 100 MB next to the `rasterio` GDAL): writing the GeoPackage result of an area
  `boundaries`/`cadastre download` ([ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D5). What to do: update the
  installation (`pip install -U kartograf` or `pip install -e .` in the repo) -
  `pyogrio` is installed together with the package; without it, downloading area features
  ends with an import error (packages and other commands work).
- `landcover download --format` also accepts `GML`, only with `--year`
  (BDOT10k yearly archive); `--year` with `--product bdot10k` means the archive
  year (previously only CORINE). Without `--year` it works as before
  (current GPKG/SHP packages); `--format GML` without `--year` is an `Error:`
  with a hint. What to do: nothing.
- Documentation of the `update="force"` contract with respect to the provider cache ([USAGE 2](USAGE.md#2-python-library),
  [ARCHITECTURE](ARCHITECTURE.md), docstrings of `DownloadManager`/`LandCoverManager`):
  `force` refreshes the cache opened by the function itself; a provider passed in
  as a ready instance keeps its cache (full refresh:
  `MetadataCache(refresh=True)`). Behaviour unchanged. What to do: nothing.
- UX review 0.8.0, CLI help (UX-15, 23, 26-34, 44): every `download`,
  `soil hsg` and `elevation availability` has command examples in `--help`
  (checked by a test like `project add`); `project init/add/remove/download/
  status/verify` and `cache stats/clear/path` have descriptions. Uniform help
  sections (`Produkt i obszar`, `Parametry produktu`, `Wynik i aktualizacja`),
  `--country` right after `--product`, metavars in Polish (`ROZDZIELCZOSC`,
  `UKLAD`, `SKALA`), one `--output` text (`Katalog magazynu (wymagany):
  pliki w <DIR>/<dir>/...` with the directory from the registry; the same in the error
  for missing `--output`). `maps`: the description and `--sheet-system` state that the sheet system
  applies only to ZTM (CZ). `soil list-layers` and the `--property`/`--stat` help
  in Polish with units (one description map). `landcover list-layers` for
  ZABAGED/Data50/Data250: only layer names and a sentence that `--layers` applies
  only to BDOT10k and BDOO; CORINE years with the kind of data (1990 - WMS preview
  only). The main `kartograf --help` describes the groups without claiming that each
  has `download` and `list-sources`. Docstring of `kartograf/__init__.py`:
  all sources and collection groups. What to do: nothing.
- `kartograf parse` recognises CZ sheet codes without network (UX-25): SM5 sheet
  (`CTES96`), TM33 tile (`302_5550`, with extent in EPSG:3045) and ZTM sheet
  (`0510-D-11`, `NM-34-07-1-D-15`) - system, CRS and commands accepting a
  sheet code in `--sheet`; `--hierarchy`/`--children`/`--descendants` with a CZ sheet code
  is an `Error:`. ZTM patterns in `core.parser_registry.ztm_sheet_system` (one
  source for `parse` and `maps download --sheet`). What to do: nothing.
- E2E test 2026-10-19, `hint` in `kartograf-error/1` (CLI and MCP) takes
  `Przyklad:` from the product, country and area selection of the call
  (`error_report(exc, command=, given=)`, `catalog.hints.example_for(...,
  given)`; previously the first example of the command, e.g. `buildings` for
  `--product trees`); new catalog examples: `boundaries` (`admin
  --country auto --level pl=gmina,cz=obec`, `special`, `geomorphology`),
  `models3d` `trees`, `names` `world`. What to do: nothing.
- E2E test 2026-10-19, `soil list-layers --json`: `properties[]` has the fields
  `unit`, `conventional_unit`, `divisor` and `depths` (`PropertyInfo`;
  `depths` contains `0-30cm`), and `landcover list-layers --product bdot10k`
  lists all 58 BDOT10k classes (`--layers` values) instead of 15.
  Units in `--help`, `soil list-layers` and the sidecar (`extra.units`:
  `mapped`, `conventional`, `divisor`; an addition to `kartograf-meta/1`)
  are ISRIC "mapped units": clay g/kg, phh2o pH x 10, bdod cg/cm3, soc
  dg/kg, nitrogen cg/kg, cec mmol(c)/kg, cfvo cm3/dm3, ocd hg/m3, ocs
  t/ha (previously conventional descriptions). BDOT10k: `extra.source.classes`
  and `Bdot10kPackage.classes`/`absent` with `--layers`. `--property ocs`
  accepts only `--depth 0-30cm` (`ValidationError` with a list
  of available ones, code 2).
- E2E test 2026-10-19, behaviour changes with no effect on exit codes:
  a download pool unit exception other than `DownloadError` (e.g. a write
  error) in collections, land cover and LAZ stops the pool immediately (previously
  after the whole queue; `DownloadManager` still converts it to the unit status
  `failed`); `project add ... -q` is an `Error:` (code 2,
  `option=quiet`; previously `-q` was silently skipped); the WARNING log about a mismatched
  sheet system in the PL sidecar (`sources.sidecar.pl_sheet_horizontal_crs`)
  was lowered to DEBUG, because the same fact is carried by the `Notice` `SHEET_CRS_MISMATCH`
  (and the sidecar: `horizontal_crs`, `extra.source.declared_crs`); direct
  users of `DownloadManager` no longer get this logger line. What to
  do: nothing.

#### Windows and macOS portability

- Tests: the assertions hold on Windows and macOS. Documents and error details are compared
  by their POSIX paths (`Path.absolute().as_posix()`) and path components by `Path.parts`;
  fixtures are written as bytes and read as UTF-8; a case-insensitive glob, the
  platform-dependent sha256 of a ZIP (the frozen clock moves 1 s in `test_collections`),
  `shlex.quote`, `url2pathname` (`test_rcn`), `errno.EOPNOTSUPP` (`test_links`) and a TOML root
  as a POSIX path are accounted for; the chmod cases of the cache are skipped on Windows.
- Tests: the two plan tests of CI run 41689249157 (Windows 3.12) expect the POSIX store root
  the plan gives since `store_id` (`test_store_init_writes_the_marker_and_check_plans_it_without_writing`,
  `test_the_cli_check_in_words_says_why_the_root_is_a_conflict`), and the network guard of
  `tests/conftest.py` tells an IPv6 address by `isinstance(ip, IPv6Address)` instead of
  `ip.version == 6`, which mypy of the Python 3.15 jobs does not narrow (`union-attr` on
  `ipv4_mapped`).
- Tests: a smoke of the CLI as a process of its own ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) step 9,
  `tests/integration/test_cli_plain_subprocess.py`). The plain write runs the real
  `kartograf` main in a child process with only `_create_provider_and_storage` patched to
  `FakeCampaignProvider` (`tests/support/plain_driver.py`; no source can be replaced from the
  command line), and checks the exit code, `files[]`, the file in the output directory and an
  untouched default store; the installed `kartograf` script is run for the two refusals before
  any request, an output directory in a store (`output_in_store`, exit 4) and `--root` beside
  `--output-dir` (exit 2). The offline environment of a child process (user directories,
  settings, dead loopback proxies, `PYTHONUTF8=1`) is `tests/support/offline_process.py`.
- Documentation: plain mode beside the store in [`docs/ARCHITECTURE.md` 1](ARCHITECTURE.md#1-overview-and-design-principles), 3.3 and 4.x (the two
  targets, the refusals, the flows on the handle root of a plain write) and in `README.md` (the
  `output_in_store` refusal, the `conflict` exit code, the path of a plain report, no sidecar
  for a plain file).

#### Projects move to Archiwista (ADR-057)

- The data commands that `validate_command`, `run_command` and `check_command` call through their
  own checks live in `kartograf.data_commands.DATA_COMMANDS` (formerly
  `kartograf.project.commands.COMMANDS`); a new data command adds its declaration and one entry
  there.
- `kartograf commands schema` keeps every fact (`operation_id: <id>`, `effects: ...`) whole on
  one line; the wrap of the text split `operation_id:` from the id once the project fact was gone.

**Breaking**

- Projects are removed from Kartograf; Archiwista keeps them
  (`archiwista-project.json`). Gone
  without aliases (projects were never released, ECO-020): the CLI group `project` (`init`, `add`,
  `remove`, `download`, `status`, `verify`), the MCP tools `kartograf_project_*` and the tool family
  `project`, the package `kartograf.project` and the public names `init_project`, `open_project`,
  `add_project_task`, `remove_project_task`, `download_project`, `check_project`,
  `get_project_status`, `verify_project`, `Project`, `ProjectTask`, `PinnedFile`, `ProjectReport`,
  `TaskResult`, `ProjectCheck`, `FileCheck`, `PROJECT_LOCK` and `ProjectLockedError` (the reason
  `project_locked`), the notice `project_geometry_changed`, the documents
  `kartograf-project-state/1`, `kartograf-project-report/1` and `kartograf-project-check/1`, and
  `kartograf.testing.build_project`. A `kartograf-project.json` is no longer read; it is not
  migrated. The availability text no longer prints the `In a project: kartograf project add NAME`
  line.
- What only projects used goes with them: `parse_command(tasks=)`, the catalog's `Param.task`,
  `Command.task_options` (use `Command.call_options`) and `Command.project_task` (the commands of
  kind `data`), the parameter kind `options`, the effect `project_write`,
  `kartograf.catalog.kinds.options_to_json`, `options_from_json`, `check_options_json` and the
  `base_dir` of `convert_arguments`, `check=` of `envelope.outcome_of` and `exit_code_of`,
  `EncodeContext.store`, and `ToolSpec.task_options` (now `ToolSpec.data_options`). A read-only MCP
  server hides no tool any more.

#### Nogat standard 1.0 adoption

- The Nogat standard is cited as 1.0, the number of its first publication on Nogat's `main`
  (Nogat ECO-056; the draft called it 2.1): the copy `schemas/nogat/error_registry.json` comes
  from Nogat `4bb6659`, so `kartograf._errors.STANDARD_VERSION` is `"1.0"`; [ADR-048](DECISIONS.md#adr-048-adoption-of-the-nogat-standard-10-layout-tooling-and-versions) to [ADR-058](decisions/0058-geometry-requests-select-by-features.md)
  and `CLAUDE.md` name 1.0.
- `pyproject.toml` has the discovery metadata of AGI-10.1: `[project.urls]` with `Homepage`,
  `Source` (was `Repository`), `Documentation`, `Changelog` and `Issues`, and the classifier
  `Topic :: Scientific/Engineering :: Hydrology`; `twine check` passes on the built distribution.
- Docstrings follow the numpy convention (ruff `D`) and `mypy --strict` passes
  over `src` and `tests` (DEV-7.2, DEV-7.3); coverage floor 80 (DEV-7.5).
- `tests/` is split into `unit`, `integration`, `contract` and `support`.
- The living documents [`docs/DECISIONS.md`](DECISIONS.md), [`ARCHITECTURE.md`](ARCHITECTURE.md), `CHANGELOG.md`, [`USAGE.md`](USAGE.md),
  [`SCOPE.md`](SCOPE.md) and [`PRD.md`](PRD.md) are written in English (ECO-005, DEV-2.1): the same sections and
  numbering, the identifiers, flags, schema names, error codes and the Polish text that the
  tool prints are unchanged, and a Polish name that has no English one (sheet code, voivodeship,
  county, municipality, sheet index, NMT, NMPT) is glossed at its first use. Headings are
  English, so every link of the form `file.md#anchor` to a heading of these documents has
  the English anchor (`USAGE.md#96-mcp-server`, `ARCHITECTURE.md#36-json-documents-kartograf-1`);
  the tests that look up a section by its title use the English title.
- `llms.txt` is generated (`kartograf commands guide --format llms`) and English: the layout
  of llmstxt.org (a summary, then link lists with raw links, at most 8,000 characters before
  the first list; DOC-5.1, DOC-5.2). `AGENTS.md` is new (at most 200 lines and 16 KiB;
  DOC-4.2). Both are derived files: `tests/contract/test_agent_guide.py` (in place of
  `tests/contract/test_llms_txt.py`) compares them with the generator byte for byte, keeps
  them within the budgets of DOC-1.7 and checks that the parser of the CLI reads every
  command line of them. Regenerate them after a change of the catalog, the error registry
  or the templates ([USAGE](USAGE.md) 9.7).
- The rule of `CLAUDE.md` for the agents of other repositories no longer says "do not create
  `AGENTS.md`": the generated `AGENTS.md` and `llms.txt` are the interface of an agent that
  uses Kartograf.
- `README.md` is English and follows the 14 sections of DOC-2.1 (at most 400 lines, a summary of
  at most 400 characters, absolute links, an Install line per interface from Git, a Quick
  start with the shape of every output, a Capabilities table, MCP configuration for Claude
  Code, Cursor, Codex and VS Code, Related tools, the five most common errors and the table
  of variables with the backup notes). `tests/contract/test_readme.py` checks the order, the
  budgets, the links, the names in the table, and runs every example: the command lines as
  written, the Python blocks and the MCP call, against the fake index of the download tests.
- `CLAUDE.md` is English within 200 lines and follows DOC-3.1: critical rules, rules for
  code, environment and commands, the rules for agents of other repositories, a code map, a
  documentation map, the session workflow, the link to the entry of Kartograf in the Nogat
  `ecosystem.yaml`, and a `Deviations` section (DEV-1.2). Its section for other repositories is
  "Rules for agents of other repositories" (it was "Agenci z innych repozytoriow").
- `docs/DEVELOPMENT_STANDARDS.md` is deleted (DEV-1.3: a project holds no copy of the Nogat
  standard). Its project rules are in `CLAUDE.md`, and its recipes for a new command, a land
  cover provider, a PL sheet parser and a collection product are in [`docs/ARCHITECTURE.md`](ARCHITECTURE.md)
  4.11 and 5. Entries of this changelog and of [`docs/DECISIONS.md`](DECISIONS.md) that cite
  `DEVELOPMENT_STANDARDS` or `STANDARDS x.y` cite the deleted document ([ADR-009](DECISIONS.md#adr-009-expanding-development_standards-and-implementation_prompt) is
  superseded by [ADR-048](DECISIONS.md#adr-048-adoption-of-the-nogat-standard-10-layout-tooling-and-versions)).
- `llms.txt` no longer calls the README Polish.

**Breaking**

- The `message` and the `hint` of the error document `kartograf-error/1` are English for the
  classes that already moved into the message catalog: the hints of an invalid argument
  (`Allowed values of --product: a, b. Example: kartograf ...`, `Options: --sheet, --bbox.`), of
  a wrong command line (`The options of the command: ...`), of a sheet code (`Sheet code
  formats: ...`), of the cache, of a sidecar and of an I/O or internal error, and the messages
  `interrupted (Ctrl-C)` and `terminated (SIGTERM)`. The text mode of the CLI prints them in
  Polish by default (`--lang pl`); the last line of stderr is always English. The other
  library texts moved into the catalog area by area ([ADR-053](decisions/0053-message-catalog-and-english-machine-output.md)); a client that matched the
  Polish `hint` matches the English one or the `code` and `details`.
- The library texts of the areas that moved into the message catalog are English by default and
  Polish with `--lang pl` ([ADR-053](decisions/0053-message-catalog-and-english-machine-output.md)), area by area: the sheet code parsers and geometry readers
  (`core`), `sheet_info`, the argument conversion (`catalog/kinds.py`) and the bbox check
  (`Invalid bbox: <reason>. Expected: ...` is one catalog message), the CRS transformations and
  the GeoPackage writer (`transform`), the transport engines, the metadata cache and the CLMS Auth
  Proxy (`transport`, `cache`, `auth`), the providers (`providers`: GUGiK, CUZK, CORINE and
  SoilGrids), the source registry, the hydrologic soil groups and the land cover orchestration
  (`sources`, `hydrology`, `landcover`) and the text the CLI prints for a person (`cli`: tables,
  status lines and notes; `--lang en` prints English, the default stays Polish), the command
  catalog (the declarations of `catalog/commands/*`, the section titles and placeholders of
  `--help`, the text of `commands list` and `commands schema` and the usage errors of the parser:
  `<group> <command> --help --lang en` prints English; the message of a usage error and of the
  unknown command of `command_schema` is English in the error document), the command
  layer, the store read API with the names of its segments, the cache, source and layer documents,
  the fixture builders (the root modules; the `directory` of a source is `<crs>` and
  `<vertical-crs>`; `kartograf-mcp` says English only and has no `--lang`), the downloads
  (`download/*`: the registry texts that the help lists are catalog messages too, so the Polish
  help is Polish where English leaked; `notices.size_text` and `names_text` return catalog
  messages and `notices.count_text` with its noun tables is gone; the error of a failed unit is
  English in the report and Polish at the terminal) and the projects (`project/*`: the checks of
  the manifest, the lock, the operations and the data commands of the tasks; the problems and
  the details of a task are English in the result and Polish at the terminal). A client that
  matched the Polish text matches the English one or the `code` and `details`.
- The package lives in `src/kartograf/` (ECO-011). Import paths do not change;
  repeat an editable install made before (`uv sync --locked --all-extras`).
- `kartograf.__version__` is `0.8.0.dev0` on `develop` (REL-1.1); the release
  commit sets `0.8.0`. A requirement `kartograf>=0.8.0` does not accept the
  development version: a consumer pins the commit with `>=0.8.0.dev0,<0.9` until the tag
  exists, then the tag `v0.8.0` with `>=0.8.0,<0.9` (REL-5.3, REL-5.6).
- The `dev` extra is the `dev` dependency group; environments are installed with
  `uv sync --locked --all-extras` from the committed `uv.lock` (DEV-6.2, DEV-6.3).
- [`docs/DECISIONS.md`](DECISIONS.md) has LF line endings (DEV-14.1).
- Error codes and exit codes follow the Nogat registry (ERR §4, [ADR-049](decisions/0049-nogat-error-registry-mapping.md)). `code` of
  `ValidationError`, `UsageError` and `ParseError` is `validation_error` (exit 2) with
  `details.reason` `invalid_input`, `usage` and `invalid_sheet_code`; `NoCoverageError`
  and `YearRangeError` are `no_data` (exit 14, reasons `no_coverage` and
  `year_out_of_range`); `DownloadError` is `source_unavailable` (5); `CacheError` is
  `store_unavailable` (reason `cache`, 8); `InvalidSidecarError` is `data_error` (reason
  `invalid_sidecar`, 7); `TransformError` is `calculation_error` (reason
  `transform_failed`, 13); `TransformUnavailableError` is `unsupported` (reason
  `transform_unavailable`, 15); `OSError` is `io_error` (9); Ctrl-C is `cancelled` (130);
  `KartografError` itself is `internal_error` (1). The codes `invalid_input`,
  `usage_error`, `invalid_sheet_code`, `download_failed`, `no_coverage`,
  `year_out_of_range`, `cache_error`, `invalid_sidecar`, `transform_failed`,
  `transform_unavailable`, `kartograf_error` and `interrupted` no longer exist, and
  every CLI error exits with the registry exit code of its code instead of 1. Consumers
  that compared `err.code` (Retman: `no_coverage`) read `err.code` and `err.reason`, or
  catch the class.
- The document `kartograf-error/1` follows AGI-4.3: keys `code`, `title`, `message`,
  `hint`, `details`, `exit_code`, `command`. The `exception` key is removed, `hint` and
  `command` are left out when there is none, and `details` always exists with `reason`
  first (`ErrorReport.exception` is gone, `ErrorReport.title` is new).
- The default metadata cache is `<cache_dir>/kartograf/metadata.db` (by default
  `~/.cache/nogat/kartograf/metadata.db`) for the CLI, the library and the MCP server
  ([ADR-050](decisions/0050-nogat-user-environment.md), DEV-18.2). Nothing is written to the current directory any more:
  `<cwd>/.kartograf_cache.db` and the former cache file of the MCP server
  (`~/.cache/kartograf/metadata.db`) are not read; delete them (the cache holds lookups and
  is rebuilt on demand). `kartograf cache path` (`get_cache_path`) says where the file is;
  `kartograf.cache.defaults.DEFAULT_CACHE_FILENAME` is `CACHE_FILENAME` (`metadata.db`).
- Every CLI command except `config show`, and the start of `kartograf-mcp`, stop with a
  `ConfigError` (`validation_error`, exit code 2, `details.reason` `invalid_config`) when
  `nogat.toml` cannot be used (unreadable, not UTF-8 text, invalid TOML, a section that is
  not a table, or missing when `NOGAT_CONFIG` names it) or `lang` is not `pl` or `en`.
  `KARTOGRAF_DEBUG=0` (and `false`, `no`, `off`) is now off; any other non-empty value is on.
- `platformdirs>=4` is a dependency.
- Every command id is `<group> <verb>` (AGI-2.2, the `command` of the result envelope):
  `kartograf parse` is `kartograf sheet parse`, `kartograf catalog` is
  `kartograf commands list`, `sheet find` is the former `find_sheets` and `store overview`,
  `store entries` and `store sidecar` are the former `store_overview`, `store_entries` and
  `store_sidecar` (commands that only the API had: they have a CLI now, see Added). The CLI words, the catalog ids
  (`get_catalog(command=...)`), the `command` of `kartograf-error/1` and the hints that
  name a command change; the library functions are unchanged (the MCP tools are renamed, see
  below).
- A notice is `{level, code, message}` in every document and in `kartograf.notices.Notice`
  (the AGI-4.2 notice): the key and the attribute `text` are now `message` (the same word
  as in `kartograf-error/1`); the text itself is unchanged (Polish ASCII until the message
  catalogue). `kartograf-plan/1` documents saved before this change (`--plan FILE`) have
  `text` in their notices and are rejected: write the plan again with `--check-updates`.
- `kartograf-availability/1` has the new key `failed` (before `notices`): the countries a
  `--country auto` check could not examine, as `UnitFailure` (`unit`, `country`, `error`,
  `kind`); it is `[]` when `ok` is true.
- Every `--json` output and every MCP result is the result envelope `kartograf-result/1`
  (AGI-4.2, [ADR-051](decisions/0051-result-envelope-and-outcome-exit-codes.md)): `tool`, `version`, `command`, `check`, `status`, `result` (the document
  that was printed before, with its own `schema`), `items` (one entry per unit of a batch) and
  `notices`. Consumers read the old document from `result` (Retman, Archiwista).
- A result with `ok: false` exits with 10 (`partial`: a unit succeeded) or 11 (`failed`: none
  did) instead of 1; exit code 1 is only `internal_error`. The MCP server returns such a
  result without `isError`; only an error document is an error (AGI-5.7).
- The error document `kartograf-error/1` is the last line of stderr in both modes (AGI-3.3,
  compact and ASCII); with `--json` it is no longer on stdout, which stays empty. A syntax
  error of argparse in text mode ends with it too.
- `run_command` and `check_command` return `CommandResult` (the envelope); the report is
  `.result`, and `run_command(plan=)` takes `check_command(...).result`.
- The command catalog is the documents `kartograf-command-list/1` and `kartograf-commands/1`
  (AGI-2.4, [ADR-052](decisions/0052-command-catalog-documents-and-mcp-server.md)). `kartograf commands list` takes no argument and prints the list: the groups
  with their products and every command with its `operation_id`, summary, MCP families,
  `read_only` and `check`. `kartograf commands schema --command "<group> <verb>"` prints one
  command (Nogat `commands-1`): its options with allowed values and their meanings, result,
  effects, rules, examples with a result excerpt, errors and the Polish texts in `i18n.pl`.
  `get_catalog`, `data_commands`, `Catalog`, `CommandInfo`, `ParamInfo`, the document
  `kartograf-catalog/1` (its views, `--params`, `group`, `params` and `tables`, the tables of exit
  codes, error codes and schemas) are removed: migrate to `list_commands()` and
  `command_schema(command)`; the twelve data commands are the values of `project add --command`
  (`project_task` in the declarations). The hint of a usage error says
  `kartograf commands schema --command "<id>"`.
- The MCP server refuses a path outside `--allow-dir` with the registry code `forbidden`
  (exit code 12 in the error document) instead of `validation_error`, and `kartograf-mcp`
  without the `mcp` package ends with `missing_dependency` (exit code 6, the error document as
  the last line of stderr, hint `uv add "kartograf[mcp]"`) instead of a text line and exit code
  1; `create_server` raises `MissingDependencyError`, not `ImportError`, and
  `kartograf.mcp_server.INSTALL_HINT` is gone.
- The MCP server is rebuilt on the catalog ([ADR-052](decisions/0052-command-catalog-documents-and-mcp-server.md), AGI section 5). The 29 tools with the old
  names are gone without aliases; there is one tool per command of the catalog that has a family,
  39 of them, named by the `operation_id` `kartograf_<group>_<verb>`: `elevation_download` is
  `kartograf_elevation_download`, `parse_sheet` is `kartograf_sheet_parse`, `find_sheets` is
  `kartograf_sheet_find`, `commands_list` is `kartograf_commands_list`, `commands_schema` is
  `kartograf_commands_schema`, `store_overview` is `kartograf_store_overview`, `project_status` is
  `kartograf_project_status`, and so on; `list_sources` and `list_layers` with a `group` argument are
  one tool per group (`kartograf_<group>_list_sources`, `kartograf_landcover_list_layers`,
  `kartograf_soil_list_layers`). The tools `check_updates` and `project_check_updates` and the family
  `check` are gone: the check is the argument `check_updates` of each tool that writes and has a plan.
  `--tools` takes `discovery`, `availability`, `data`, `project`, `store` and `core` (the ten tools of
  the main tasks).
- The MCP server is read only by default (AGI-1.3). Without `--allow-writes` a tool that writes and
  has a plan (the twelve data commands and `project download`) is offered as its plan-only variant:
  no `update`, `plan`, `workers` or `summary`, `check_updates` fixed to `true`, `readOnlyHint: true`,
  and a call is the plan; `project init`, `project add` and `project remove` are not offered and
  answer `forbidden` (12), as does an option of a run. Before, every data tool downloaded. Start
  `kartograf-mcp --allow-writes --allow-dir DIR` to download inside `DIR`; `--allow-writes` needs
  `--allow-dir` (usage error, exit code 2).
- Every MCP tool has an `outputSchema` (the result envelope `kartograf-result/1`, self-contained) and
  the annotations `title`, `readOnlyHint`, `destructiveHint`, `idempotentHint` and `openWorldHint`,
  all set; `kartograf_commands_list` and `kartograf_commands_schema` carry
  `_meta["anthropic/alwaysLoad"]`. The descriptions, the descriptions of the properties (the texts of
  the catalog) and the server instructions are English, within 600 and 4,096 characters. `tools/list`
  is about 207,000 characters, not 30,000 ([ADR-052](decisions/0052-command-catalog-documents-and-mcp-server.md), decision 9): a client that loads every
  definition should start the server with `--tools core` (64,000). `kartograf.catalog.tools` has
  `tool_specs(families, *, allow_writes)` and `hidden_tools`; `Command.tool` and
  `check_arguments_schema` are removed; `kartograf.mcp_server` has `build_instructions`, and
  `create_server(allow_writes=)` raises `ValidationError` (not `ValueError`) for an unknown or empty
  family, a relative `allow_dirs` entry and `cache=True`.

#### Data output (ADR-054)

The Nogat convention ECO-051 / DEV §19 gives every writing command two modes: plain files with
`--output-dir` (`-o`) and the versioned store with `--root`, and the default store when it
names neither. The entries below are the steps of the branch `feature/data-output`, one commit
each; "Migration guide: data output" at the end of this section lists what a caller changes.

**Breaking**

- A parameter that names a store root is `root` ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 1): the download and check
  functions of every track, `DownloadManager`, `LandCoverManager`, `HSGCalculator`,
  `run_command`, `check_command`, `validate_command`, `init_project`, the read API
  (`list_segments`, `list_partitions`, `iter_store`, `describe_store`, `list_store_entries`),
  `Project.root`, the `root` key of `kartograf-project/1`, `StoreOverview.root` and
  `StoreEntries.root`. The CLI flag of the store is `--root`; `-o` and `--output` as a store
  root are gone, without an alias (`output_dir` and `-o` are reserved for the plain directory
  of the next steps). The layout, the sidecars and every result are unchanged. Consumers:
  Archiwista (`Project.root`, the read API names, the manifest key), Retman (`root=` in
  `validate_command`, `run_command`, `check_command` and `DownloadManager(output_dir=...)`),
  Hydrograf (`DownloadManager(output_dir=...)` in `backend/scripts/download_dem.py`).
- `DownloadManager(provider, *, root=None, ...)`, `LandCoverManager(provider, *, root=None,
  cache=True)` and `HSGCalculator(provider=None, *, root=None, cache=True)` take the provider
  first and the store as the keyword `root` ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 1, DEV-19.1: the target options are
  keyword-only): `DownloadManager(tmp, provider)` is now `DownloadManager(provider, root=tmp)`.
- A call without a store works on the default store ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 2, DEV-19.2): `root` is
  optional in every function, command, `kartograf-project/1` (`project init`) and tool, and `--root`
  in every command. The default is `KARTOGRAF_ROOT`, `[kartograf] root` of `nogat.toml`, else
  `<data_dir>/kartograf` (`kartograf.config.resolve_root`); a command that used to fail with
  "`--root` required" now writes there. `project init` writes the default root, as an absolute
  path, into the manifest. The MCP server accepts a call without `root` only when the default
  store lies inside `--allow-dir` (`forbidden` otherwise). An empty `root` is a
  `validation_error` (`option` `root`), not the default.

- The store has a marker, `kartograf-store.json` ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 8, DEV-19.12 to DEV-19.14;
  schema `kartograf-store/1` with `schema`, `tool`, `created_at`, `producer_version`). The
  first publication of a version into a new root, or one without a file, writes it
  (`kartograf.marker.prepare_store`); a download that fails leaves none behind. The checks run
  before the first byte of a write and of a plan (`--check-updates` creates nothing): a root
  that has the layout of a store (files in `nmt/`, `laz/`, `hsg/`..., of this version or of
  0.7.x) and no marker is `store_unavailable` (`details.reason` `no_marker`, hint `kartograf
  store init --root DIR`); a root that holds other files is `conflict` (`not_empty`); a store
  never nests in another store of any tool (`nested_store`: markers of the ancestors, of the
  root and below it, found by file name alone). `kartograf.testing` builds its stores with the
  marker. The first write into an existing 0.8.0-dev store, or into a directory that holds
  other files (a project folder, a cache), now fails: run `kartograf store init --root DIR` on
  the store, or give a new or empty directory.
- `kartograf store init [--root DIR]` (`init_store`, MCP `kartograf_store_init`, document
  `kartograf-store-init/1`) writes the marker of a store; a root that has the layout and no
  marker is verified first (the top level holds product directories of Kartograf only and every
  sidecar is `kartograf-meta/1`: `data_error`, `invalid_layout` with `details.problems`) and its
  files are not touched. It is a command that writes: a server that does not write
  (`--allow-writes`) does not offer the tool.
- Errors: `ConflictError` (registry `conflict`, exit code 4; `details.reason` is set per
  instance: `nested_store`, `not_empty`), `StoreUnavailableError` (`store_unavailable`, reason
  `no_marker`) and `InvalidLayoutError` (`data_error`, `invalid_layout`); `KartografError`
  takes `reason=` for the classes that have several.
- `kartograf-meta/1` gains the optional `producer` (`kartograf`) and `producer_version`
  ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 9, DEV-19.16) beside `kartograf_version`, which stays; nothing is renamed.
  Every sidecar the writers produce has them, the bare sidecar of a provider without a
  descriptor too. The typed `Sidecar` of the read API has both fields; a sidecar written
  earlier has neither key, and the view reports `kartograf` and the value of
  `kartograf_version` (`raw` stays as it is).
- `--check` replaces `--check-updates` ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 6, DEV-19.10, AGI-3.4): the CLI flag of
  every command that plans, the library and catalog option (`check` instead of `check_updates`
  in `parse_command`, `format_command`, `run` of the pinned command lines), the argument of the
  MCP tools (`check: true` plans without writing) and the project commands. The plan is the
  same document (`kartograf-plan/1`), and no alias is kept. Consumers that pass `check_updates`
  to an MCP tool or `--check-updates` to the CLI change the name.
- The engine of plain output, `kartograf.output` ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 3, DEV-19.4 to DEV-19.11; the
  library only, no command uses it yet): `resolve_target(output_dir=, root=)` (both given is
  `validation_error`, `details.reason` `exclusive_options`; neither is the default store),
  `plan_plain` and `refuse` (the target list is checked as a whole before the first byte:
  `duplicate_output_name`, `output_in_store`, `output_exists`, every offending path in
  `details.paths`), `Staging` (`<dir>/.kartograf-incoming/<host>_<pid>_<token>/`, one chunked read
  for size and SHA-256, `os.replace`, removed on success, error, SIGINT and SIGTERM, leftovers
  over 24 hours removed by the next run) and `FileResult`. `ValidationError` takes an instance
  `reason`.
- The reports of `kartograf-download/1` list `files[]` as DEV-19.19 says ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 10):
  `{unit, country, path, size_bytes, sha256, status}`, in the store with `label` and
  `version_path` (`path` stays the standard path) and with `newer`, `unverified`, `same_as` when
  set, instead of `files[].file.{path, status, label, ...}`; the same for `raw[]` and `inputs[]`.
  The status in the document is `new`, `unchanged` or `relabeled`: the file statuses `local` and
  `reused` are `unchanged` there, and the Python attribute `VersionedFile.status` keeps both
  words. `VersionedFile.size_bytes` is new (and `local_file`, `committed_file` build the
  outcomes of the tracks). The reports also have `mode`, `root`, `output_dir` and `skipped[]`
  (`{id, reason, message}`, filled by the plain mode of the next steps); `kartograf-plan/1` has
  `mode`, `root`, `output_dir` (its key `store` is `root`: a plan file of 0.8.0-dev is not read,
  make a new one) and its items `action`, `path`, `reason` (plain plans). The Python attributes
  `item.file.path`, `.status`, `.label` are unchanged. Consumers: Hydrolog and Hydraulik read
  `files[].path`, Archiwista and Retman the report of a download.
- Plain mode at the seam of the tracks ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 3, DEV-19.4 to DEV-19.9): the download
  and check functions of `laz`, `cz_laz`, `cz_sheets`, `cz_contours`, `cz_cutout`, `cutout` (PL
  WCS), `orto_cutout` and `cz_orto` take the keyword `output_dir` beside `root` and write ordinary
  files, named as in the store, into that directory: no sidecar, no version, no link, no
  `versions/`. The targets are checked as a whole before the first byte (`conflict`:
  `duplicate_output_name`, `output_in_store`, `output_exists`, every path in `details.paths`);
  `update="force"` replaces existing files, each with `os.replace`; `update="upgrade"`, `plan`
  and `all_campaigns` are `validation_error` `store_only_option` (hint `--root`). The files go
  through `<output_dir>/.kartograf-incoming/<host>_<pid>_<token>/`, which is created at the first
  transfer and removed on success, error, SIGINT and SIGTERM. `download_data(output_dir=)` and
  `check_data(output_dir=, force=)` run the check of the whole request first, so a request over
  two countries is judged as one list; the reports have `mode` `plain`, `output_dir` and the
  file statuses `written` and `replaced`, and a check lists `action`, `path` and `reason` of each
  target (a conflict is a result).
- PL sheets in plain mode ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 5, DEV-19.4; adopted from D12 and D13 of the
  template branch): `DownloadManager(provider, output_dir=...)` and `download_data(output_dir=)`
  write one file per sheet, `<sheet>.<ext>`, taken from the newest flight DECLARED FULL
  (`full_sheet is True`) within the year bounds, not the newest flight: a file in a plain
  directory has no sidecar that says it is partial. A sheet that has flights in the range and
  none of them full is left out: a `warning` notice `skipped_incomplete` names the sheets (the
  first ten) and the hint `--root`, `skipped[]` lists `{id, reason, message}` for each, and
  `DownloadResult.incomplete` maps the sheet to its newest partial flight; the other sheets are
  written. When every sheet is left out the command fails with `no_data`, `details.reason`
  `skipped_incomplete` (a failed unit per sheet, exit 11; `check` raises the same
  `NoCoverageError(reason="skipped_incomplete")`). The year options filter the flights as in the
  store, with the same `YearRangeError`; `--full-sheet` is an `info` notice
  `full_sheet_redundant` and has no effect; `all_campaigns` is `store_only_option`. The rule
  applies to plain mode only. `DownloadResult` has `written`, `replaced` and `incomplete`,
  `YearRangeCheck` and `SheetInspection` an `incomplete` entry, and `NoCoverageError` takes an
  instance `reason`.
- Plain mode of the collections, land cover, soil and HSG ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decisions 3, 11 and 12):
  `download_collection`, `download_landcover`, `download_soil`, `calculate_hsg` and their
  `check_*` twins take `output_dir` beside `root`; the `check_*` functions also take `force`, so
  that a plan lists `replace` for an existing file (in the store `force` of a check has no
  effect). `LandCoverManager(provider, *, root=None, output_dir=None, cache=True)` and
  `HSGCalculator(provider=None, *, root=None, output_dir=None, cache=True)` take it too. A unit
  is one file, `<unit><ext>`, in one flat directory (`0208.zip`, `1465.gpkg`,
  `<coordinates>.tif`); the request is judged as a whole before the first byte, as for the
  other tracks. BDOT10k with `keep_raw` writes the GPKG and the original package, `<teryt>.gpkg`
  and `<teryt>.zip` (`raw[]` lists the ZIP; no sidecar says which package a GPKG came from).
  SoilGrids and CORINE files have no edition label in plain mode, and no edition is asked.
  `calculate_hsg(output_dir=)` fetches the clay, sand and silt inputs into private directories
  of the staging directory (`Staging.scratch`) and writes only the HSG raster, named as in the
  store: `inputs[]` is empty, nothing is reused, and its plan has the one target without
  asking the source. `kartograf.output.writes` (the decorator the managers share),
  `report_target` and `unit_of` are new.
- The two targets in every interface ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decisions 1, 11, 13 and 14): `output_dir` (`-o`,
  `--output-dir`, path role `output`) and `root` (`--root`, path role `root`) are one optional
  `one_of` group `target` of the catalog entry of each of the twelve data commands
  (`elevation`, `imagery`, `landcover`, `soil` and `soil hsg`, and `boundaries`, `cadastre`,
  `models3d`, `hydro`, `names`, `maps`, `geodesy` `download`); neither writes the default store.
  The CLI, `run_command`, `check_command` (which also takes `force`), `validate_command`, the
  project task functions and the MCP tools pass them to the library, which checks the pair:
  both is `validation_error` (`exclusive_options`, `details.option` `root`, `details.options`
  `["output_dir", "root"]`; the parser does not exclude them, so every interface answers with
  the same document). With `output_dir`, `--upgrade`, `--plan` and `--all-campaigns` are
  `store_only_option` naming `--root`; `--check --force` is a valid plan that lists `replace`,
  `--check` and `--upgrade` still exclude each other in the parser and `--upgrade --force` is
  one error line (exit 2). `project *` and `store init` are store-only and say so in their
  catalog entry (rule `Store only: ...`); a project task takes no `output_dir`. The CLI prints
  the status words `zapisano` and `zastapiono` (`written`, `replaced` with `--lang en`) and the
  summary `Zapisane: N, zastapione: M, bledy: K (DIR)` (`Written: N, replaced: M, errors: K
  (DIR)`) for a plain write, and the plan lines `do zapisania`, `do zastapienia (--force)` and
  `konflikt: ...` (`to write`, `to replace (--force)`, `conflict: ...`); they are catalog
  messages ([ADR-053](decisions/0053-message-catalog-and-english-machine-output.md)). The catalog texts, `AGENTS.md`, `llms.txt`, the MCP instructions and
  [`docs/USAGE.md`](USAGE.md) describe both modes.
- MCP ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 13, DEV-19.3): `output_dir` is checked like every path (absolute, inside
  `--allow-dir`: `forbidden`, `details.reason` `outside_allowed_dirs`); the default store is
  checked only when the call names neither target; `check` with `update=force` plans the
  replacement on a server that writes, and a server that does not write answers `forbidden`
  (`details.reason` `writes_disabled`) to any option of a run, as before.
- A real command that is interrupted (tests drive `kartograf elevation download --output-dir` in
  a process of its own): SIGINT ends it with exit 130 (`cancelled`) and SIGTERM with 143
  (`terminated`), the staging directory is gone and a target that existed with `--force` is
  whole; a plain write needs no hard link and no symlink.
- The command layer drives every command of the catalog (AGI-2.1; [ADR-052](decisions/0052-command-catalog-documents-and-mcp-server.md) erratum 1, which closes
  the gap that decision 6 of ADR-052 and decision 14 of [ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) kept open): `parse_command`,
  `validate_command`, `format_command`, `run_command` and `check_command` take any command of
  `kartograf commands list`, by its name or its `operation_id`, not the twelve data commands
  only. Nothing there knows a command by name: the function, its arguments, the required options,
  the allowed values, the bounds of an integer, the rules among the options (`one_of`, `requires`,
  `excludes`) and the `check_*` twin come from the declaration (`Command.call_options`,
  `kartograf.catalog.arguments.check_call`); the twelve data commands keep the validation of
  their own function. The options of a call are the keys of `kartograf commands schema`; `root`,
  `output_dir`, `update`, `plan`, `workers` and `summary` are given by name beside them, and a
  command that has no such option refuses it (`validation_error`, `details.option`; `output_dir`
  for a command that works on a store only is `store_only_option`). A read-only command returns
  its document in the envelope `kartograf-result/1` (the one the CLI `--json` prints, compared in
  `tests/integration/test_commands_catalog.py` for every command that runs offline), `store init`
  writes the marker, `project init`, `project add` and `project remove` change the manifest, and
  `project download` takes the metadata cache like the data commands. `check_command` of a
  command that has no check is `validation_error` (`details.reason` `no_check`, `details.option`
  `check`), as in Hydrolog and Retman; it returns `CommandResult[UpdatePlan | ProjectCheck]`. An
  unknown command is `validation_error` with `details.allowed` the 45 names. `project add` is one
  call with the options `command` and `options` (what `command_schema` says): `parse_command`
  reads the words after the task name into them, `format_command` writes them back, and a flag
  of a run in that line is `validation_error`. A line that leaves a required option to the
  default of its flag (`--project` of a project command) parses to it (`project_dir` `.`), so
  every parsed line validates.
- `store init --check` (`check_store`, `kartograf-plan/1`, MCP `check`; DEV-19.10): the plan of the
  marker without writing it, one position of the track `store`: `missing` with the action `write`
  where `init_store` would write it, `current` where the root has it. A root that `init_store`
  refuses as a `conflict` (`nested_store`, `not_empty`) is the one conflict position and the plan
  is `ok` (exit 0, as for a data command); every other refusal is raised (`data_error` for a
  layout that fails the verification or a marker that is not `kartograf-store/1`). The tool
  `kartograf_store_init` is offered as a plan on a server that does not write (37 tools instead
  of 36).

- `store_root()` (`kartograf.store_root`, `kartograf.config.store_root`; `StoreRoot` with `root`,
  `source`, `name` and `marker_exists`) is the public read-only accessor of the default store root
  (DEV-19.2): the root by the order of DEV-18.1 (`KARTOGRAF_ROOT`, `[kartograf] root`,
  `<data_dir>/kartograf`), the layer that gave it and whether `kartograf-store.json` is a file in it.
  It reads no store: nothing is listed or measured, unlike `get_config().store` (which measures the
  size); Obserwator exposes the same function. It replaces the internal `config.store_root()` that
  returned the bare path (use `.root`).
- `store_state(root)` (`kartograf.store_state`, `kartograf.marker.store_state`; requested by
  Archiwista, whose adapter kept a copy of the judgement, as Retman does) says what a directory is
  to a write into the store and writes nothing: `marked`, `layout` (a write is `no_marker`), `new`
  (the first write marks it) or `foreign` (`not_empty`), by the judgement of the writer itself
  (`prepare_store`, `init_store`). A nested store raises `ConflictError` (`nested_store`) and a
  marker of another schema `InvalidLayoutError`, as a write does. A marker that cannot be read is
  now the `OSError` of the read (`io_error`, exit 9) in `store_state`, in every write and plan of
  a store and in `store init`, not `invalid_layout` (`data_error`, exit 7): a file that cannot be
  read says nothing of its schema ([ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) erratum 2).

##### Migration guide: data output (ADR-054, DEV §19)

What a caller of Kartograf (Python, `kartograf`, MCP) or a reader of its files has to change. The
entries above give the reasons and every detail; this is the list to follow. The names are those
of the unreleased 0.8.0, so no earlier release has to keep working, no data is migrated and no
alias exists.

**The two targets and the default store (DEV-19.1, DEV-19.2).** `output_dir` (`--output-dir`,
`-o`) writes plain files named as in the store, `root` (`--root`) writes the versioned store;
`--force` replaces existing plain files; the two exclude each other (`validation_error`,
`exclusive_options`). A command that names neither writes the store at the first of `--root`,
`KARTOGRAF_ROOT`, `[kartograf] root` of `nogat.toml` and `<data_dir>/kartograf`
(`kartograf config show --json` names it and its source), never into the working directory. The
MCP server writes only inside `--allow-dir` and with `--allow-writes`, so a default root outside
the allowed directories is `forbidden`.

| Old (0.8.0-dev) | New |
|---|---|
| `-o`, `--output DIR` as the store root of a command | `--root DIR` (store); `-o`, `--output-dir DIR` writes plain files |
| `output_dir=` as the store of `download_data`, `download_collection`, `download_landcover`, `download_soil`, `calculate_hsg`, the track functions, their `check_*` and `validate_*` twins, `run_command`, `check_command`, `validate_command`, `init_project` | `root=`; `output_dir=` is the plain directory |
| `DownloadManager(output_dir, provider)`, `LandCoverManager(output_dir, provider)`, `HSGCalculator(output_dir, provider)` | `DownloadManager(provider, *, root=None, output_dir=None, ...)` and the same for the others: the provider first, the targets keyword-only |
| `Project.output_dir`, the key `output_dir` of `kartograf-project/1`, `StoreOverview.output_dir`, `StoreEntries.output_dir` | `root` (an old manifest is not read: `project init` again) |
| `list_segments(output_dir)`, `list_partitions`, `iter_store`, `describe_store`, `list_store_entries` with `output_dir` | the same functions with `root` (optional: the default store) |
| a command without `--output` fails ("required") | it writes the default store |
| `--check-updates`, `check_updates` (CLI, `parse_command`, `format_command`, MCP argument) | `--check`, `check` (the plan `kartograf-plan/1` is the same document) |
| `kartograf-plan/1` with `store`, items with `status` only | `mode`, `root`, `output_dir` (a plan file of 0.8.0-dev is not read); plain items have `action` (`write`, `replace`, `conflict`), `path`, `reason` |
| `files[].file.{path, status, label, ...}` and `raw[]`, `inputs[]` likewise | `files[]` = `{unit, country, path, size_bytes, sha256, status}` (+ `label`, `version_path`, `newer`, `unverified`, `same_as` in the store) |
| file statuses `local`, `reused` in documents | `unchanged` (the Python attribute `VersionedFile.status` keeps both words); plain: `written`, `replaced` |
| reports without `mode` | `mode` (`plain` or `store`), `root` or `output_dir`, `skipped[]` (`{id, reason, message}`) |
| a store without a marker | `kartograf-store.json` (`kartograf-store/1`: `schema`, `tool`, `created_at`, `producer_version`), written by the first write; `kartograf store init --root DIR` marks an existing 0.8.0-dev store |
| sidecar `kartograf-meta/1` with `kartograf_version` | also `producer` and `producer_version` (optional; `kartograf_version` stays) |
| a work file `.part` beside a target (plain mode did not exist) | staging `<dir>/.kartograf-incoming/<host>_<pid>_<token>/`, removed after every run (success, error, SIGINT, SIGTERM); older leftovers (24 h) are removed by the next run |

**Plain mode (DEV-19.4 to DEV-19.11).** One file per unit named as in the store, in a flat
directory (`N-34-130-D-d-2-4.asc`, `0208.zip`, `<coordinates>.tif`, `CTES96.laz`), no sidecar, no
`versions/`, no standard path, no `full_sheet/`, no hard link: it works on FAT, exFAT and SMB. The
whole list of targets is checked before the first byte: a name two files share is `conflict`
(`duplicate_output_name`), a store of Kartograf or Obserwator as the directory is `conflict`
(`output_in_store`), an existing file without `--force` is `conflict` (`output_exists`); the error
lists every path in `details.paths`. `--force` replaces each existing target with `os.replace` and
deletes nothing else. The year options filter the flights as in the store. **PL sheets (NMT,
NMPT, orthophotomaps) take the newest FULL flight, not the newest flight:** a file without a
sidecar cannot say it is partial; a sheet without a full flight is skipped (warning
`skipped_incomplete`, `skipped[]`), all skipped is `no_data` (`skipped_incomplete`, exit 11);
`--full-sheet` is an `info` notice and `--all-campaigns` is store-only. BDOT10k `keep_raw` writes
`<teryt>.gpkg` and `<teryt>.zip`; `soil hsg` fetches the SoilGrids inputs into the staging
directory and writes only the HSG raster (`inputs[]` is empty).

**Results (DEV-19.19).** Every writing command lists `files[]` with `size_bytes` and `sha256`
(computed while the file is written) and the status `written` or `replaced` (plain) and `new`,
`unchanged` or `relabeled` (store). `--check` plans each plain target as `write`, `replace` (with
`--force`) or `conflict`; a plan with conflicts is `ok` (exit 0), only the run fails.

**Errors** (codes of the registry; `details.reason` is the precision):

| Code (CLI exit) | `details.reason` | When |
|---|---|---|
| `conflict` (4) | `output_exists` | a plain target exists and there is no `--force`; `details.paths` lists every such file |
| `conflict` (4) | `duplicate_output_name` | two targets of one request have one name; `details.paths` |
| `conflict` (4) | `output_in_store` | the directory is, lies in or would enter a store of Kartograf or Obserwator (hint `--root`) |
| `conflict` (4) | `nested_store` | the root lies in, holds or nests a store of any tool |
| `conflict` (4) | `not_empty` | a new store in a directory with other files and no layout |
| `store_unavailable` (8) | `no_marker` | a root that has the layout and no marker; hint `kartograf store init --root DIR` |
| `data_error` (7) | `invalid_layout` | `store init` found a foreign file or an invalid sidecar (`details.problems`) |
| `validation_error` (2) | `exclusive_options` | `output_dir` with `root` (`details.option` `root`, `details.options` both) |
| `validation_error` (2) | `store_only_option` | `--upgrade`, `--plan`, `--all-campaigns` or a project task with `output_dir` (hint `--root`) |
| `no_data` (14, units 11) | `skipped_incomplete` | every PL sheet of a plain request lacks a full flight |
| `forbidden` (12) | `writes_disabled`, `outside_allowed_dirs` | an MCP run on a server that does not write, or a path (or the default root) outside `--allow-dir` |

**Unchanged.** The store layout (`versions/`, the hard-linked standard path and `full_sheet/`), the
sidecar `kartograf-meta/1` apart from the two optional fields, the read API apart from the name
`root`, `kartograf-result/1`, the exit codes and the error registry, the project manifest apart
from the key `root`, and the MCP tool names.

**Per consumer** (checkouts of 2026-10-25; each changes with its pin):

- **Archiwista** (`src/archiwista/adapter/kartograf/adapter.py`): `project.output_dir` (line 645)
  is `project.root`, and the manifest key `output_dir` is `root`; the read API calls (`list_segments`
  at 120 and 317, `iter_store` at 424) take `root` (a positional store keeps working, a keyword
  changes); `probe` follows DEV-19.12 and DEV-19.13 (a root with the layout and no marker is
  `store_unavailable`, `no_marker`; the read API itself does not require the marker); read the
  marker fields and `producer`, `producer_version` of the sidecar; the statuses are `new`,
  `unchanged`, `relabeled`. `docs/PLAN_v0.1.md` (lines 45-50, 826) quotes the old names. The
  judgement of the marker in `adapter/kartograf/marker.py` is `kartograf.store_state(root)`.
- **Retman** (`src/retman/tools/kartograf/`): `client.py:188`, `:195`, `:258` and `:273` pass
  `output_dir=` (and the flag `--output-dir`) for the store: pass `root=` (`--root`); `store_dir`
  need not stay required, since a default store exists; `handlers.py:84` and `:137` build
  `DownloadManager(output_dir=...)`: `DownloadManager(provider, root=...)`; a step that writes into
  its result folder can pass `output_dir` (plain files; `--force` where it may repeat) and read
  `files[].path`; `check_updates` becomes `check`. `src/retman/stores.py`
  (`kartograf_store_state`, `KARTOGRAF_TREES` and the search for other stores) copies the
  judgement that `kartograf.store_state(root)` gives: `marked`, `layout`, `new`, `foreign`, with
  `nested_store` and a marker of another schema raised.
- **Hydrolog:** no package dependency; `docs/INTEGRATION.md` (lines 410-452) calls
  `download_soil(output_dir=...)` for plain files and `HSGCalculator()`: both are real now
  (`output_dir` plain, `root` the store, neither the default store), and `AGENTS.md:143`
  (`kartograf soil download ... --output-dir`) is a valid call. Read `files[].path` of `--json`;
  with `--force` where the file may exist.
- **Hydraulik** (worktree `poc-poznan-screening`, `docs/poc/2026-10-15-poc-design.md:101`): the
  Kartograf calls of the proof of concept are the 0.7.x CLI: `kartograf elevation download ...
  --output-dir DIR` writes plain files and `--root DIR` the store; read `files[].path` of `--json`.
- **Hydrograf** (`backend`): `scripts/download_dem.py:130` builds `DownloadManager(output_dir=...)`,
  `scripts/download_landcover.py:118` and `core/cn_calculator.py:242` build
  `LandCoverManager(output_dir=..., ...)`: these name the store, so pass `root=` (the same
  layout) with the provider first (`DownloadManager(provider, root=...)`,
  `LandCoverManager(provider, root=...)`), or keep a directory as `output_dir=` for flat plain
  files (another layout: `<sheet>.asc` without `versions/`); `HSGCalculator()` (`core/
  cn_calculator.py:137`, `scripts/bootstrap.py:710`) now writes the default store unless it is
  given `root=` or `output_dir=`. The other `output_dir=` of `bootstrap.py` (lines 560, 593, 644,
  996) are Hydrograf's own functions and need no change.

#### Breaking changes

- The default mode (without `--check-updates`/`--upgrade`) does not ask the source
  about the file with the local version (live test 2026-10-16, erratum 3 of [ADR-036](DECISIONS.md#adr-036-versioned-store)):
  the `http` signal (SM5 sheets, TM33 DMR 4G tiles, LAZ CZ, contours CZ,
  ZTM, KU packages, national RUIAN/HY-NET files) without `HEAD`, the `metadata`
  signal (SoilGrids, CORINE CLMS, orthophoto CZ, files from ATOM feeds)
  without checking the release, BDOT10k map sheets without GetFeatureInfo.
  The line `lokalna wersja ... (bez sprawdzania; --check-updates)`, in the API
  `VersionedFile.unverified == "unchecked"` and `newer = None`. Previously every
  run asked the source (offline 3 attempts and `Warning:`, up to 19 s; maps
  offline code 1) and appended `dostepna nowsza`. PL sheets and LAZ PL tiles
  ask the sheet index (Polish skorowidz) as before (file selection). What to do: check freshness
  with `--check-updates` (`check_*`), download newer content with
  `--upgrade`; code reading `VersionedFile.newer` in the default mode of these
  tracks gets `None`.
- Download status lines and `--check-updates` lines have one subject:
  the file path under `--output` in every track (previously the sheet code (Polish godło), the file name
  of a unit with several files, `82707_..._N-34-...laz` in the LAZ download, but
  the sheet code in the check, the bbox coordinates in the collection check); the same applies to the line
  `Error: ... zrodlo zmienilo sie od planu`. Project lines: `task:
  unit (file): state` (previously `orto_cz: CTES96: ok` four times). What to
  do: adjust scripts reading these lines to the path under `--output`
  (library unchanged: `VersionedFile.path`, `PlanItem.segment`/
  `hierarchy`/`name`).
- `hsg_statistics()` computes areas and percentages for the task area
  (`request` of the HSG sidecar: bbox in EPSG:2180 - with `--geometry` its
  envelope - or the sheet frame), not for the whole raster: a SoilGrids cell
  on the edge counts by its share in the area, the sum of areas = the area
  (live test 2026-10-17: a 2 x 2 km bbox gave 420.91 ha). Besides the groups
  `A`-`D` there is the key `nodata` (`percent` = share in the area); the `percent` of groups
  is the share of the area with data, `count` = cells touching
  the area; group descriptions (`description`, `HSG_DESCRIPTIONS`) in Polish.
  A file without a sidecar with the area - the whole raster. What to do: code iterating over the
  result skips the key `nodata` or iterates over `HSG_VALUES`; the percentage computed
  previously from raster pixels is no longer returned.
- The sidecar field `product` in land cover and HSG is the `--product` value as
  in the other groups (live test 2026-10-17): `bdot10k`, `bdoo`,
  `corine`, `zabaged`, `data50`, `data250` (previously `landcover`), raster
  `soil hsg` - `hsg` (previously `soil`; the command and directory name `hsg/`).
  `soil download` (without `--product`) stays `soil`. The field `product` of
  land cover descriptors = this value (the group is determined by the directory
  `landcover/`). What to do: code recognising a file by `product ==
  "landcover"` checks `dataset` or the new value.
- `UnitFile.unit` of a cutout (`download_data(..., cutout=True)`, PL and CZ) is the
  grid coordinates (`<coords>`, like the area units of a collection), not a
  path under `output_dir`; the project line `task: unit (file)`
  of a cutout has the same subject as other tasks (previously `trueorto:
  true-orto/pl_1992_0.05m/bbox/...tif (...tif): ok`). CLI download lines
  unchanged (path under `--output`). What to do: read the cutout path
  from `UnitFile.file.path`.
- UX consistency review 0.8.0 (input errors before the network, CLI = API):
  - `--layer` without `--geometry` is an error in every data command
    and in `project add` (previously the value was silently ignored and saved
    in the manifest). What to do: remove `--layer` (BDOT10k/BDOO data layers
    are selected with `--layers`).
  - LAZ PL rejects `--resolution`, `--sheet-system` and `--scale` (like LAZ
    CZ; previously ignored). What to do: remove these flags from LAZ downloads.
  - An area of explicit `--country pl|cz` (`--bbox`, envelope of `--geometry`)
    lying outside the country envelope ends with `ValidationError` with the
    area in EPSG:4326 and a hint about `--bbox-crs`/axis order (previously
    "brak obiektow"/"Brak arkuszy" after querying the source). What to do: fix
    `--bbox-crs` or the coordinates (`names --product world` unchanged).
  - The notice "skorowidz GUGiK niedostepny - uzyto lokalnej wersji"
    (`DownloadManager`) has the code `CHECK_FAILED` instead of `UNVERIFIED_LOCAL`;
    `UNVERIFIED_LOCAL` only means "local version of a source without a cheap
    signal" (`info`). What to do: code checking `Notice.code` for a sheet index
    failure - `CHECK_FAILED`.
  - The CLI does not expand abbreviations of long flags (`--out` does not mean `--output`,
    `--lay` is not an abbreviation of `--layer`/`--layers`); `--plan` without
    `--check-updates`/`--upgrade` is an `Error:` with code 2 (`ValidationError`,
    `option: plan`; previously a parser error, also code 2). What to do: write full
    flag names.
  - `--sheet` with a PL sheet code and `--sheet-system` other than the sheet code's system
    (`elevation`/`imagery download`, e.g. a PL-1992 sheet code with `--sheet-system
    2000`) is an `Error:`/`ValidationError` before the network (previously the flag was
    silently ignored); a matching value may still be given. What to do: remove
    `--sheet-system` (the sheet system follows from the sheet code).
  - `project init` without `--output`: `Error:` as in the data commands (code 2,
    as before; previously a parser error); `init_project(output_dir=None)` is a
    `ValidationError`. What to do: nothing (exit code unchanged).
  - `landcover download` and `landcover list-layers` select data through
    `--product` like every data group ([ADR-044](DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions); previously `--source`/`-s`).
    `--source` and `-s` end with a parser error (code 2) with a hint about
    `--product`; `--product soilgrids` (like the former `--source soilgrids`)
    points to the `soil` group. Error messages name `--product <x>`
    (e.g. `--teryt dziala tylko z --product bdot10k ...`), the CHOICE column of
    `landcover list-sources` - `--product bdot10k`. The task option key of the project
    `landcover download` is `product` (previously `source`). What to
    do: in scripts replace `--source X`/`-s X` with `--product X`;
    in a hand-written `kartograf-project.json` the key `source` with `product`
    (`project add` writes the new key).
  - `soil hsg --summary` prints HSG statistics (share and area of
    groups A-D, no data) instead of `--stats` ([ADR-044](DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions); next to `soil download
    --stat` the name was confusing); `--stats` ends with a parser error (code 2)
    with a hint about `--summary`, and `project add ... soil hsg --summary` is an
    `Error:` (a printing option, not a task option). What to do: in scripts
    replace `soil hsg ... --stats` with `--summary`.
  - The PL image cutout has one pair of functions for orthophoto and true orthophoto
    ([ADR-044](DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions) D3): `download_image_cutout`/`check_image_cutout` (result
    `ImageCutoutResult`) are in `kartograf.__all__`, all arguments
    named (`bbox=` as in `download_data`), `coverage` optional (`None`
    for true orthophoto; orthophoto requires it as before); the 0.8.0-dev wrappers
    `download_orto_cutout`/`check_orto_cutout` and the name `OrtoCutoutResult`
    removed without aliases. What to do: `download_orto_cutout(bbox, ...)` ->
    `download_image_cutout(product="orto", bbox=bbox, ...)` (the same for
    `check_*`), `OrtoCutoutResult` -> `ImageCutoutResult`.
  - The download and check functions from `kartograf.__all__` accept
    only named arguments, like `download_data` (live test
    2026-10-17): `bbox=` in `download_pl_cutout`/`check_pl_cutout`,
    `download_cz_cutout`/`check_cz_cutout` and `download_laz_area`/
    `check_laz_area`, `sheet=` in `download_cz_sheet`/`check_cz_sheet`
    and `download_cz_orto_sheet`/`check_cz_orto_sheet` (previously the first
    argument was positional); a positional argument is a `TypeError`. Project
    functions (`download_project`, `check_project` and the rest of the family) have
    only the project directory positional. What to do: `download_pl_cutout(bbox,
    ...)` -> `download_pl_cutout(bbox=bbox, ...)`, `download_laz_area(bbox,
    ...)` -> `download_laz_area(bbox=bbox, ...)`,
    `download_cz_sheet("CTES96", ...)` -> `download_cz_sheet(sheet="CTES96",
    ...)`; the same for the remaining functions and their `check_*`.
  - Project state in the API: `get_project_status` instead of `project_status`
    ([ADR-044](DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions) D4; a verb like `init_project`, `verify_project`), without an
    alias; `kartograf project status` unchanged. What to do: replace
    `project_status(...)` with `get_project_status(...)`.
- The public API of land cover, SoilGrids and HSG downloads is command-level
  functions ([ADR-044](DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions) D5), without aliases: `download_landcover(product=...,
  output_dir=..., teryt=|sheet=|bbox=|geometry=, layer=, update=, plan=,
  workers=, on_notice=, ...)` and `check_landcover` with a selection consistent
  with `landcover download`; `download_soil(output_dir=..., sheet=|bbox=|
  geometry=, property=, depth=, stat=, ...)` and `check_soil` corresponding to
  `soil download`; `calculate_hsg(output_dir=..., sheet=|bbox=|geometry=,
  depth=...)` and `check_hsg` with the same selection (HSG computes only
  SoilGrids `stat="mean"`) and `hsg_statistics(path)`. The results
  `LandCoverReport`, `SoilReport` and `HsgReport` have `files:
  tuple[UnitFile, ...]`, `failed: tuple[UnitFailure, ...]` (errors of
  individual files and units, then `ok=False`), `stale`, `notices`
  and `ok` (complete data); `LandCoverReport.raw` is the separate versions of the
  original ZIP (`keep_raw`), `HsgReport.files[0].file` - the HSG raster,
  `HsgReport.inputs` - the downloaded clay/sand/silt. BDOT10k from an area downloads
  every county (Polish powiat). Input errors (incorrect options) still end with
  `ValidationError`. `LandCoverManager`, `HSGCalculator`,
  `LandCoverResult`, `LandCoverAreaResult`, `LandCoverFailure`
  and `HsgResult` are not exported from `kartograf.__all__`. There is no
  `timeout` parameter of the command functions or `collections.run_request` (the limit
  of the provider/channel). What to do: replace the former methods with functions
  from `kartograf.__all__` - `LandCoverManager(out,
  "bdot10k").download(teryt=t)` -> `download_landcover(product="bdot10k",
  output_dir=out, teryt=t)` (`product=` only in land cover; `check` ->
  `check_landcover`), `LandCoverManager(out, "soilgrids").check(...)` ->
  `check_soil(output_dir=out, ...)`, `HSGCalculator(out).calculate_hsg(...)`
  -> `calculate_hsg(output_dir=out, ...)` without `stat=` (analogously
  `check_hsg`), `calc.get_hsg_statistics(path)` -> `hsg_statistics(path)`;
  `result.file` -> `report.files[0].file`, `result.files` ->
  `report.files` (field `.file`), original ZIP versions from `report.raw`,
  HSG inputs from `report.inputs`; read a missing unit coverage and other failures
  from `report.failed` and `report.ok`, not from a file handling exception;
  remove passing `timeout=`.
- Orthophoto under `--country auto` (plan D, [ADR-042](DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) D13): an area at the
  border yields PL sheets and SM5 CZ sheets (CUZK) instead of narrowing to PL
  (the `Notice` `auto_narrowed_to_pl` for `--product orto` alone disappears; CZ
  files in `orto/cz_sjtsk/`, shared `extra.parent_request`). `--resolution`
  with `--product orto` without `--cutout` is an error for PL and CZ (sheets
  have the source pixel). What to do: PL sheets only - `--country pl`
  (`country="pl"`); remove `--resolution` from orthophoto sheet downloads
  (cutout pixel: `--cutout --coverage ... --resolution ...`).
- The CLI in command groups by data type ([ADR-039](DECISIONS.md#adr-039-cli-command-groups-by-data-type), without aliases): each group
  has its own flags and `--help`, and `list-sources` prints its sources from the registry
  (without network). The old commands end with a parser error (code 2) with the name of the new one.

  | Until now | Now |
  |---|---|
  | `kartograf download --product nmt\|nmpt\|laz ...` | `kartograf elevation download --product nmt\|nmpt\|laz ...` |
  | `kartograf download --product orto ...` | `kartograf imagery download --product orto ...` (without `--vertical-crs` and `--min-density`; `--resolution` only with `--cutout`; `--country pl\|cz\|auto`) |
  | `kartograf landcover download --source bdot10k\|corine ...` | `kartograf landcover download --product bdot10k\|corine ...` ([ADR-044](DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions)) |
  | `kartograf landcover download --source soilgrids ...` | `kartograf soil download ...` (without `--source`) |
  | `kartograf landcover list-layers --source soilgrids` | `kartograf soil list-layers` |
  | `kartograf soilgrids hsg ...` | `kartograf soil hsg ...` |
  | `kartograf parse`, `kartograf cache` | unchanged |

  New: `kartograf <group> list-sources` in every data group; a missing `--product`
  gives a message with the products of that group only; `--sheet` and `--year` have
  a single definition in every data group ([ADR-039](DECISIONS.md#adr-039-cli-command-groups-by-data-type) D4, D5). The library, sidecar
  and `data/` layout are unchanged. Python: `kartograf.cli.commands` has no
  `cmd_landcover` or `cmd_soilgrids`, `parse_bbox_arg` is in
  `kartograf.cli._args`. What to do: in scripts replace the commands according to the table
  (`--product orto` -> `imagery download`, other products ->
  `elevation download`, SoilGrids -> `soil`); Python code using
  library functions needs no changes.
- digital terrain model (NMT) and digital surface model (NMPT) PL from the variant registry ([ADR-041](DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report), plan A): resolutions,
  vertical CRSs and formats are known to a single registry `kartograf.sources.variants`
  (CLI and API validation, `--help`, `list-sources`, store segment, selection of the
  sheet index record); NMPT has 0.5m, 0.6m and 1m grids.
  - `elevation download --product nmpt` requires `--resolution`;
    `GugikNmptProvider(session=None, *, vertical_crs, resolution,
    format="ASC", cache=None)` - `resolution` has no default value. What to
    do: add `--resolution 1m` / `resolution="1m"`; existing NMPT 1 m data
    stays in the segment `nmpt/pl_<crs>_1m_<vcrs>` (key
    `pl.gugik.nmpt`).
  - Removed without aliases: `kartograf.providers.pl.nmt_vertical_crs`,
    `require_nmt_vertical_crs`, `NMT_5M_VERTICAL_CRS`,
    `GugikProvider.SUPPORTED_RESOLUTIONS`, `SUPPORTED_VERTICAL_CRS`,
    `SUPPORTED_VERTICAL_CRS_5M`, `get_supported_resolutions()`,
    `get_supported_vertical_crs_for_resolution()`,
    `GugikNmptProvider.SUPPORTED_RESOLUTIONS`,
    `FileStorage.SUPPORTED_RESOLUTIONS`, `GugikLazProvider.WFS_ENDPOINTS`
    and `WMS_SKOROWIDZE_ENDPOINTS` (`GugikProvider`, `GugikNmptProvider`).
    What to do: variants from `kartograf.sources.variants.variants(product=,
    country=, vertical_crs=, resolution=, system=, format=)` (fields `label`,
    `vertical_crs`, `format`, `source`, `index_ref.endpoint`);
    `GugikProvider.is_wcs_available()` stays.
  - The NMT/NMPT sheet index is read from the GUGiK WFS (the same index as the availability
    report and LAZ) instead of WMS GetFeatureInfo; the record must have the format
    of the variant in the `format` field and in the URL ending. Sidecar of new sheets:
    `extra.source.index_url` = WFS service address, `extra.source.layer` = WFS
    type (`SkorowidzNMT2025` instead of the WMS layer `SkorowidzeNMT2025`); files,
    segments and the freshness signal (`index`) of existing data are unchanged.
    What to do: nothing; scripts comparing `extra.source.layer` with the WMS
    layer name - the new name.
- The cutout mode is explicit, and CRS names describe their roles ([ADR-038](DECISIONS.md#adr-038-explicit-cutout-mode-and-crs-names---cutout---horizontal-crs---sheet-system),
  without aliases). CLI: `--target-crs X` -> `--cutout --horizontal-crs X`
  (`--cutout` enables a single cutout instead of sheets, `--horizontal-crs` is
  required with it, without `--cutout` it is an `Error:`), `--system` -> `--sheet-system`.
  A CZ area (`--bbox`/`--geometry`, also the CZ part under `--country auto`)
  requires `--cutout --horizontal-crs`, natively `--horizontal-crs EPSG:5514`
  (until now a CZ cutout was produced without the flag). Under `auto` a PL+CZ area no longer
  gives PL sheets next to a CZ cutout: with `--cutout` the PL part is a WCS cutout
  (1 m only, no campaigns), PL sheets are given by `--country pl`; the `Notice`
  `campaign_opts_pl_only` is removed (campaign options under `auto` with CZ are
  now an `Error:`). Library: `download_data`/`check_data(...,
  sheet_system=, cutout=False, horizontal_crs=None)` instead of `system=`,
  `target_crs=`; `download_pl_cutout`/`check_pl_cutout`/`download_cz_cutout`/
  `check_cz_cutout(..., horizontal_crs=)`, `create_cz_raster_provider`/
  `CuzkRasterProvider(horizontal_crs=)`; `SheetParser(sheet, sheet_system=)`
  and `SheetParser.sheet_system`, `find_sheets_for_bbox(...,
  sheet_system)`, `find_sheets_for_geometry(..., sheet_system=)`;
  `SUPPORTED_TARGET_CRS` -> `CUTOUT_CRS`. The no-coverage hint says
  `--sheet-system`; a cache entry with the `--system` hint is
  refreshed. Sidecar unchanged. What to do: in scripts replace the flags,
  add `--cutout --horizontal-crs EPSG:5514` to CZ area downloads; in
  code replace the argument names and add `cutout=True` to
  `download_data(horizontal_crs=...)`.
- `DownloadManager.download_sheet`, `download_hierarchy` and
  `download_sheets` now return `DownloadResult` instead of a path or a list of
  paths. `result.files[godlo]` contains a tuple of `VersionedFile` (among others `path`,
  `version_path`, `label`, `status`), and `result.stale` and `result.notices`
  pass on outdated plan items and data notices.
  `check_updates(manager, sheets)` -> `manager.check_sheets(sheets)`;
  `upgrade(manager, plan)` -> `manager.download_sheets(sheets, update="upgrade",
  plan=plan)`. Removed `last_result`, `last_sheet`, `UpgradeReport` and the
  `SheetFetch` export; the manager's `max_workers=` -> `workers=`, added
  `year=` and `on_notice=`. What to do: use the returned value,
  update method calls and file reads from `result.files`, and print notices
  from `on_notice` without reprocessing `result.notices`.
- Metadata cache (Z6, [ADR-037](DECISIONS.md#adr-037-cli-and-api-consistency)): public functions (`download_data`,
  `check_data`, the `download_*`/`check_*` paths, `download_landcover`/
  `check_landcover`, `download_soil`/`check_soil`, `calculate_hsg`/
  `check_hsg`) accept `cache: MetadataCache | bool = True` -
  by default the same file as the CLI (`<cwd>/.kartograf_cache.db`); until now the
  library worked without a cache. `update="force"` skips cache reads
  (like `--force`). What to do: a process in a directory without write permission or
  stateless tests - `cache=False`; a custom file - `cache=MetadataCache(...)`.
- PL cutout: `download_pl_cutout(*, bbox, horizontal_crs, ...)` and
  `check_pl_cutout(*, bbox, horizontal_crs, ...)` accept the same
  selection arguments (all keyword-only), `download_pl_cutout` gets
  `plan=`, `cache=` (`True` = default cache in cwd) and `on_notice=`;
  `PlCutoutResult.notices` carries notices about the cutout size
  (`cutout_size`, before the first WCS request) and a cutout without data
  (`all_nodata`). `prepare_pl_cutout` and `run_pl_wcs_cutout` were removed,
  `PlCutout` is an internal step (outside `__all__`).
  What to do: pass `bbox=` and `horizontal_crs=` by name;
  `check_pl_cutout(cutout)` -> `check_pl_cutout(bbox=bbox,
  horizontal_crs=..., output_dir=..., vertical_crs=..., product=...)`; execute
  the plan through `download_pl_cutout(..., plan=plan)`.
- CZ: a CZ sheet has the public API `download_cz_sheet(*, sheet, output_dir,
  product, vertical_crs, resolution=None, update, plan, cache, on_notice)`
  and `check_cz_sheet` with the same arguments (`CzSheetResult`; SM5 sheet
  NMT `5m` only / NMPT `0.5m`, TM33 tile requires a label; `product`
  since plan B).
  `check_cz_cutout(*, bbox, output_dir, product, horizontal_crs,
  vertical_crs, resolution)` accepts the arguments of `download_cz_cutout` (without provider
  and `image_crs`); `download_cz_cutout` gets `plan=`, `on_notice=`,
  `cache=True` (default cache in cwd). CZ results have `notices`
  (`all_nodata` instead of a log warning). `run_cz_cutout` is outside the API.
  What to do: `run_cz_cutout(provider, bbox, ...)` ->
  `download_cz_cutout(bbox=bbox, product="nmt", ...)`;
  `check_cz_cutout(provider, bbox, output_dir=, image_crs=)` ->
  `check_cz_cutout(bbox=bbox, output_dir=, product="nmt", horizontal_crs=,
  vertical_crs=, resolution=)`.
- CZ from the variant registry ([ADR-041](DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report), plan B): `CuzkDmrProvider`
  and `create_dmr_provider` removed without aliases - in their place
  `CuzkRasterProvider(product, resolution, session=None, cache=None,
  horizontal_crs=None, *, vertical_crs)` and `create_cz_raster_provider` with the same
  signature (`product` = `"nmt"`|`"nmpt"`, model from the registry:
  NMT `2m` DMR 5G / `5m` DMR 4G, NMPT `0.5m` DMP OK / `2m` DMP 1G);
  `sm5_signal(sheet)` -> `file_signal(sheet)` (SM5 file and TM33 tile).
  `download_cz_sheet`/`check_cz_sheet`/`download_cz_cutout`/
  `check_cz_cutout` require `product=`. `GugikLazProvider.download(url,
  ...)` -> `download_tile(url, ...)` (A5-7: the provider's `download` takes
  a sheet code). A TM33 DMR 4G tile with `--vertical-crs EVRF2007` is a ready CUZK
  ETRS89 file (EPSG:3045, no warp and no vertical operation, signal `http`);
  a version from a warp stored in the store before this change stays local
  with `Info:` (unchecked; a 0.7.x file in the standard path is
  replaced on the first download). `--country auto` with `--product nmpt`
  no longer narrows to PL (CZ has NMPT): a PL+CZ area with `--resolution
  0.5m` (DMP OK) requires `--cutout`, and the PL cutout has 1 m only. What to do:
  `CuzkDmrProvider(res, ...)`/`create_dmr_provider(res, ...)` ->
  `CuzkRasterProvider("nmt", res, ...)`/`create_cz_raster_provider("nmt",
  res, ...)`, `sm5_signal` -> `file_signal`; add `product="nmt"` in the CZ
  paths; `GugikLazProvider.download` -> `download_tile`; refresh TM33 DMR 4G
  EVRF2007 tiles from a store predating this change with `--force`; download NMPT PL
  0.5m sheets at the border with `--country pl`.
- LAZ: `download_laz_area` accepts `bbox` in any supported CRS
  (CZ systems only through the pinned operation), `plan=`, `cache=True`,
  `on_notice=` (`laz_superseded` instead of printing by the CLI) and
  `workers=` instead of `max_workers=`; a new twin `check_laz_area` with the
  same arguments. `on_progress` gets `(0, total)` before the first
  tile. `run_laz_download` and `check_laz_updates` are outside the API. What to do:
  `max_workers=` -> `workers=`; `check_laz_updates(selection, ...)` ->
  `check_laz_area(bbox=bbox, output_dir=..., vertical_crs=..., ...)`; execute
  the plan through `download_laz_area(..., update="upgrade", plan=plan)`.
- The CLI `elevation download` and `imagery download` only translate flags into
  `download_data`/`check_data` (description in Added): input errors are
  `ValidationError` with text as in the CLI, data notices
  (`Info:`/`Warning:`) are produced in the library as `Notice` (among others
  `auto` clipping, no coverage, links out of range); degrees
  in clipping notices as `st.N`/`st.E` (ASCII). In the summary
  `bledy:` counts failed parts of the task (sheets without GUGiK data are
  a `Warning:`, not an error). What to do: scripts matching CLI output -
  new texts; scripts calling the CLI through `subprocess` can switch to
  `download_data` with the same values (`resolution={"pl": "1m",
  "cz": "2m"}` instead of `pl=1m,cz=2m`).
- `kartograf landcover download` and `kartograf soil hsg`: a missing or multiple
  area selection is a library error `Podaj dokladnie jeden wybor: ...`
  (land cover/HSG) or `Podaj wybor obszaru: ...` /
  `Podaj dokladnie jeden wybor obszaru: ...` (`download_data`) instead of
  English messages; new flags of these commands - Added. What to do:
  see Language (Z5) below.
- Sidecar: coordinates `request.bbox` and `extra.parent_request.bbox` always
  as floating-point numbers (`770000.0`), also for a `BBox` made of
  integers - the same file from the CLI and from the library. What to do: nothing
  (comparison of numeric values unchanged); textual comparisons of sidecars
  must accept the `.0` notation.
- Language (Z5): the help of all commands, CLI messages, `Notice` texts
  and `KartografError` errors in Polish and in ASCII only. Changed among others:
  `Invalid bbox format` -> `Nieprawidlowy bbox`, `Must provide one of` /
  `Specify only one of` -> `Podaj wybor obszaru` /
  `Podaj dokladnie jeden wybor obszaru` (`download_data`),
  `File not found` -> `Brak pliku`, `Unsupported ...`/`Invalid ...` ->
  `Nieobslugiwany ...`/`Nieprawidlowy ...`, `Found N sheets ...` ->
  `Znaleziono arkuszy w skali ...`, `Downloading ...` -> `Pobieranie ...`;
  the labels of these lines `(resolution: 1m)`, `(CZ, resolution: 5m)`,
  `(product: orto)`, `(format: TTN, resolution: -)` -> `(rozdzielczosc:
  1m)`, `(CZ, rozdzielczosc: 5m)`, `(produkt: orto)`, `(format: TTN,
  rozdzielczosc: -)`, hierarchy `Pobieranie 25 arkuszy z 7.171.21 to
  1:2000` -> `... z 7.171.21 w skali 1:2000`, `Pobieranie CZ bbox (2m,
  EPSG:5514)` -> `Pobieranie wycinka CZ (rozdzielczosc: 2m, EPSG:5514)`
  (live tests 2026-10-16/17);
  the `parse` output (`Godlo:`, `Skala:`, `Uklad:`, `Czlony:`, `Hierarchia`,
  `Arkusze potomne`), `cache stats` (`Wpisy rekordow:` ...), `sheet_parser`
  messages without Polish characters (`Nieprawidlowe godlo`), BDOT10k layer
  descriptions (`Tereny lesne`), `metavar` (`GODLO`, `KATALOG`, `PLIK`, `ROK`,
  `NAZWA`, `KOD`, `SKALA`); ASCII progress bar icons: `>` download,
  `+` downloaded, `o` skipped, `x` error, `0` no data (was `↓ ✓ ○ ✗ ∅`).
  What to do: scripts matching CLI texts or `str(exception)` - the new
  wording; better the exception type (`ValidationError`) and the exit code.

- Library: invalid input values for providers, the store, the LAZ cutout
  and the target sheet scale raise `ValidationError` (a subclass of
  `KartografError`), not `ValueError`; the CLI no longer catches
  `ValueError` as a user error. What to do: change
  `except ValueError` to `except ValidationError` for argument errors;
  do not use it to cover internal program invariant errors.
- Removed the sheet-based PL cutout track: `PlCutoutSheets`,
  `select_pl_cutout_sheets`, `run_pl_cutout`, `build_pl_cutout`,
  `build_cutout_from_sheets` and the related functions for space estimation,
  sidecar writing and restoring skipped cutouts. `PlCutoutResult`
  no longer contains sheet fields (`sheet_paths`, `missing_sheets`,
  `off_grid_sheets`, `partial_sheets`, `unverified`). What to do:
  for a 1 m NMT/NMPT cutout use `download_pl_cutout`; for a sheet mosaic,
  download the sheets separately and merge them yourself with `mosaic_and_crop`.
- `download_pl_cutout` no longer accepts the ignored parameters
  `geometry`, `layer`, `scale`, `max_workers`, `force`, `on_progress`;
  `cache` has been restored as a parameter of the shared metadata cache.
  What to do: pass the geometry envelope as `bbox`; do the selection of
  sheets, campaigns and 5 m by downloading sheets without
  `--cutout`.
- `mosaic_and_crop` no longer accepts `snap_to_source_grid` or
  `assign_crs`; `dtype=` and wrapping sources in VRT remain. What to do:
  check the grid with `check_source_grid` and, if needed,
  align the area and resample the rasters in your own code; prepare the source
  CRS before merging, without assigning it through the mosaic.
- `GridMismatchError` removed from `kartograf` and `kartograf.exceptions` —
  it was raised only by the removed sheet track (EPSG:2180 from sheets with a different
  grid phase). What to do: remove handling of this exception; the grid phase
  of your own sources is checked by `check_source_grid(...).off_grid`.
- CLI: the sheet code is given with the `--sheet` flag ([ADR-031](DECISIONS.md#adr-031-identifier-language--english-sidecar-from-070-apicli-until-v100) errata 1, no aliases):
  `kartograf download N-34-130-D-d-2-4` (0.7.x) -> `kartograf elevation
  download --sheet N-34-130-D-d-2-4 ...` (orthophoto: `imagery
  download`; also PL-2000 and CZ sheet codes, e.g. `--sheet 302_5550`);
  `landcover download --godlo` -> `--sheet`, `soilgrids hsg --godlo` ->
  `soil hsg --sheet`. `kartograf parse` takes the sheet code positionally as
  before (in the help: `GODLO`). What to do: add `--sheet` before the sheet code
  (command names: the group table above), replace `--godlo` with `--sheet`.
- Library: Polish public API identifiers replaced by
  English ones, without aliases ([ADR-031](DECISIONS.md#adr-031-identifier-language--english-sidecar-from-070-apicli-until-v100) erratum 1). `godlo` -> `sheet`,
  `godla` -> `sheets` in all parameters and attributes (among others
  `SheetParser.sheet`, `DownloadProgress.sheet`,
  `LazTile.sheet`, `DownloadError.sheet`/`NoCoverageError.sheet`,
  `DownloadManager.download_sheet(sheet)`, `check_year_range(sheets)`,
  `MetadataCache.get_record(..., sheet)`, `LandCoverManager.download(sheet=)`,
  `download_all_counties(sheet=)`); methods `download_by_godlo` ->
  `download_by_sheet` (`LandCoverManager`, `LandCoverProvider`,
  `Bdot10kProvider`, `CorineProvider`, `SoilGridsProvider`),
  `HSGCalculator.calculate_hsg_by_godlo` -> `calculate_hsg_by_sheet`,
  `BaseProvider.validate_godlo` -> `validate_sheet`,
  `horizontal_crs_for_godlo` -> `horizontal_crs_for_sheet`. `uklad` ->
  `system` (`Parser2000.system`, `ParserTM33.system`, `LazTile.system`,
  `FileStorage.get_raw_path(..., system=)`,
  `SourceDescriptor.resolve_subdir(system=)`, segment template `{system}`
  instead of `{uklad}`), in `SheetParser` `sheet_system` (`SheetParser(sheet,
  sheet_system=)`, `.sheet_system`, [ADR-038](DECISIONS.md#adr-038-explicit-cutout-mode-and-crs-names---cutout---horizontal-crs---sheet-system)), `SheetParser.VALID_UKLADY` ->
  `VALID_SYSTEMS`, `CampaignRef.zgloszenie` -> `survey_work_id`,
  `GugikOrtoProvider.WMS_SKOROWIDZE_ENDPOINT` -> `WMS_INDEX_ENDPOINT`
  (`WMS_SKOROWIDZE_ENDPOINTS` for NMT and NMPT removed - see the entry on the variant
  registry above). What to do: replace the names in calls and attribute
  reads.
  Sidecar keys and values (sheet codes) are unchanged.
- CLI and library: `--campaigns {newest,all}` and the parameter
  `campaigns="newest"|"all"` replaced by the `--all-campaigns` switch
  and the parameter `all_campaigns: bool = False` (PL sheets and LAZ).
  By default the newest flight is downloaded; the switch selects all
  flights in the year range. Model A and the text values of `request.campaigns`
  in the sidecar (`"newest"`/`"all"`) remain unchanged (parameter
  `FileStorage.list_files(campaigns=)` — see the versioned store below).
  What to do: replace `--campaigns all` with `--all-campaigns`,
  remove `--campaigns newest`; replace `campaigns="all"` with
  `all_campaigns=True`, and remove `campaigns="newest"` or replace it with
  `all_campaigns=False`; property `DownloadManager.campaigns` ->
  `DownloadManager.all_campaigns` (bool).
- No default values affecting data (CLI and API; DEVELOPMENT_STANDARDS
  11.2, [ADR-004](DECISIONS.md#adr-004-evrf2007-as-the-default-vertical-crs) erratum 1, [ADR-023](DECISIONS.md#adr-023-cuzk-engine-cz-crs-policy-and-evrf20075621-stage-1) erratum 2). Missing value: CLI `Error:`
  with a list of permitted values (code 2, before the network); API:
  `TypeError` for required signature arguments, `ValidationError`
  for missing conditional options (among others CORINE `year`, HSG `depth`).
  - CLI `elevation download` and `imagery download`: required `--product`
    (elevation: nmt|nmpt|laz|contours; imagery: orto|intensity|true-orto|
    oblique-orto), `--output`,
    `--country` with `--bbox`/`--geometry` (pl|cz|auto; with `--sheet` the country
    comes from the sheet code), `--vertical-crs` for nmt/nmpt/laz (PL EVRF2007|KRON86, CZ
    Bpv|EVRF2007), `--resolution` for NMT and NMPT where there is a choice (PL:
    variant registry labels, e.g. 0.5m|1m|5m - see the entry on the registry above;
    CZ TM33 and area: NMT 2m|5m, NMPT 0.5m|2m; the `--cutout` cutout and the SM5 sheet have
    a single value and may omit it), `--sheet-system` for PL
    `--bbox`/`--geometry` without `--cutout` (1992|2000), `--horizontal-crs`
    with `--cutout`. `--resolution` and `--vertical-crs`
    accept a single value or per-country pairs (`pl=1m,cz=2m`,
    `pl=EVRF2007,cz=Bpv`); a single value must fit every country
    of the task. `--scale`: PL-1992 is always 1:10000 — `--scale` with a PL-1992
    task is an `Error:`; PL-2000 requires `--scale` (1:5000|1:2000|1:1000|1:500)
    with `--bbox`/`--geometry --sheet-system 2000` and with a 1:10000 sheet code. The
    `Info:` about different default vertical CRSs for the PL and CZ parts is gone;
    `--sheet-system` no longer
    switches `--country auto` to PL. The no-coverage hint for
    PL-1992 does not give `--scale`.
  - CLI `landcover download`: required `--product` (in 0.7.x `--source`),
    `--output`, `--year` (corine); `landcover list-layers --product`;
    `soil download`: `--property`/`--depth`/`--stat`; `soil hsg`:
    `--output` and `--depth`.
    For BDOT10k `--format` defaults to `GPKG` (without `--year`); for
    other sources it is an error.
  - API: `DownloadManager(output_dir, provider, *, ...)` — both required,
    the parameters `vertical_crs` and `resolution` removed (the provider decides);
    `FileStorage(output_dir, *, resolution, vertical_crs, ...)`, methods
    `get_path/exists/delete/get_full_sheet_path/get_campaign_path/get_size/
    write_atomic` with required `ext`, `list_files(pattern, *, versions=False)`;
    `MetadataCache(db_path, ...)`; `GugikProvider(*, vertical_crs, resolution)`,
    `GugikNmptProvider(*, vertical_crs, resolution)`, `GugikLazProvider(*, vertical_crs)`,
    `GugikOrtoProvider(*, color)`, `create_nmt_provider(vertical_crs,
    resolution)`, `CuzkRasterProvider(product, resolution, ...,
    *, vertical_crs)`, `create_cz_raster_provider(product, resolution,
    ..., *, vertical_crs)`;
    `download_pl_cutout(*, bbox, horizontal_crs, output_dir,
    vertical_crs, product)` — the `resolution` parameter removed (cutout only
    1 m), and `prepare_pl_cutout` removed; `download_laz_area(*, bbox,
    output_dir, vertical_crs, ...)`; internal `run_laz_download` removed;
    `find_sheets_for_bbox(bbox, target_scale, sheet_system)`,
    `find_sheets_2000_for_bbox(bbox, target_scale)`,
    `find_sheets_for_geometry(filepath, target_scale, ..., *, sheet_system)`;
    `download_landcover(product=..., output_dir=...)`,
    `download_soil(output_dir=..., property=..., depth=..., stat=...)`;
    `CorineProvider.download_by_bbox/download_by_sheet(..., *, year)`;
    `SoilGridsProvider.download_by_bbox(..., *, property, depth, stat)`;
    `calculate_hsg(output_dir=..., depth=..., ...)`.
  What to do: give explicitly the values that used to be defaults (CLI: `--product
  nmt -o ./data --resolution 1m --vertical-crs EVRF2007`, with an area
  `--country pl --sheet-system 1992`; CZ `--resolution 2m --vertical-crs Bpv`;
  border areas `--resolution pl=1m,cz=2m --vertical-crs pl=EVRF2007,cz=Bpv`;
  remove `--scale` from PL-1992 tasks). Library: pass the provider
  and the directory to `DownloadManager`, `product` and `output_dir` to
  `download_landcover`, the path to `MetadataCache` (the CLI uses
  `.kartograf_cache.db` in the current directory).
- Versioned store for PL NMT/NMPT/orthophoto sheets ([ADR-036](DECISIONS.md#adr-036-versioned-store)):
  - Layout: `<segment>/kampanie/<date>_<id>/...` -> `<segment>/versions/<hierarchy>/<date>_<id>_<sha8>/<sheet_code>.<ext>`
    (immutable version, sidecar written once). No migration: `kampanie/`
    is not read (the CLI prints `Info:` once). What to do: download the data
    again (e.g. with the same command); the old `kampanie/` directory can be
    removed manually.
  - The default mode no longer automatically downloads a newer campaign with
    `newest`: the local version stays, and the CLI appends `; dostepna nowsza
    <label> (--upgrade)` and `Info:` (`DownloadResult.newer`). What to do:
    `--upgrade` / `update="upgrade"` when you want the newer campaign.
  - `--force` downloads again and refreshes the metadata cache, but overwrites
    nothing: the same content = `bez zmian`, different = a new version next to the
    old one. `--force`, `--upgrade` and `--check-updates` are mutually exclusive.
    What to do: do not combine `--force`, `--upgrade` and `--check-updates`.
  - Library: `download_sheet/download_hierarchy/download_sheets(...,
    skip_existing=)` -> `update: None | "upgrade" | "force"`. What to do:
    replace `skip_existing=False` with `update="force"`, remove
    `skip_existing=True`.
  - Hard links required: the standard path and `full_sheet/` are exclusively
    hard links to versions; a copy instead of a hard link is gone (a file
    system without hard links = sheet error). `SheetFetch.link`,
    `DownloadResult.copied` and the CLI `Warning: hardlink niedostepny ...`
    removed. What to do: keep data on ext4/NTFS/SMB; copy the store
    with `rsync -aH`.
  - `extra.parent_requests` removed (the version sidecar is immutable;
    `parent_request` = the task that created the version). `extra.coverage`
    is computed on write for every incomplete flight, never appended; a full
    flight has no measurement. What to do: group the task's files by
    `parent_request`.
  - `FileStorage.get_campaign_path` removed, `list_files(campaigns=)` ->
    `list_files(versions=)` (True = version files). What to do: read the versions of a
    sheet from `FileStorage.get_versions_root(sheet)` or
    `list_files(..., versions=True)`.
  - Provider without campaigns (mocks, foreign providers): the file is also a version
    (label = UTC download date); its sidecar is mandatory (without a
    descriptor: a trimmed sidecar), a write failure = sheet error. What to
    do: nothing.
  - CLI (`elevation download`, `imagery download`): instead of `Downloaded to`,
    `Skipped ... already exists` and `Downloaded
    N files ...` one line per file (`<sheet_code>: nowa wersja
    <label>_<sha8>` / `nowa etykieta ... (plik identyczny z
    <label>)` / `bez zmian
    ...` / `lokalna wersja ...`) and the summary `Nowe: N, nowa etykieta:
    N, bez zmian: N, lokalne: N, bledy: N`. What to do: switch scripts parsing
    the output to the new lines or to the library.
  - Failure of the sheet index without a year bound: local version for every
    strategy (previously only `newest`); with a year bound when EVERY sheet has a
    local version in the range — local versions with a warning (previously always a
    task error). Default mode only. What to do: nothing.
- Versioned store for LAZ, CZ sheets and cutouts, and PL cutouts
  from WCS ([ADR-036](DECISIONS.md#adr-036-versioned-store)):
  - LAZ: tile = version in `laz/<segment>/versions/<hierarchy>/<date>_<report>_<sha8>/<file>.laz`,
    standard path = hard link, version sidecar mandatory. A tile
    with a local version is not downloaded again; a newer survey (different
    files) is downloaded by default (D26). `run_laz_download`/
    `download_laz_area(force=)` -> `update=None|"upgrade"|"force"`,
    `LazDownloadResult.downloaded`/`.skipped` -> `.files`
    (`VersionedFile`, status `new`/`unchanged`/`relabeled`/`local`) and
    `.stale`. What to do: replace `force=True` with `update="force"`, count
    from `result.files` by `status`.
  - CZ sheets (TM33, SM5) and the CZ cutout: versions in `<segment>/versions/`,
    `bbox/<coords>.tif` and the sheet path are hard links. SM5 stores
    `ETag`/`Last-Modified` in `extra.http` and by default makes one `HEAD`
    per file with a local version (newer content only reported, `--upgrade`
    downloads). `run_cz_cutout`/`download_cz_cutout(force=)` -> `update=`,
    `CzCutoutResult.path`/`.skipped` -> `.file` (`VersionedFile`) and
    `.stale`. What to do: `force=True` -> `update="force"`, read the path
    from `result.file.path`, skipping from `result.file.status == "local"`.
  - PL cutout from WCS: `bbox/<coords>.tif` without a date in the name is a hard link
    to a version in `versions/bbox/<YYYY-MM-DD>_<sha8>/`; by default and with
    `--upgrade` a local version without PRG and WCS queries (previously every
    call downloaded), `--force` downloads again (the same content =
    unchanged). Files `<coords>_<YYYYMMDD>.tif` from 0.7.x are not recognised.
    `PlCutoutResult.path`/`.skipped` -> `.file` and `.stale`;
    `run_pl_wcs_cutout(today=)` -> `now=` (+ `update=`, `plan=`),
    `download_pl_cutout(..., update=)`; `dated_cutout_path` removed. What to
    do: read the path from `result.file.path`; download again only
    via `update="force"`/`--force`; remove old dated files manually.
  - An old plain 0.7.x file at a LAZ/CZ/cutout path is replaced by
    a hard link to the new version on the first download (D24). What to do:
    nothing (copies outside the store are not touched).
  - `download_cz_cutout`, `download_cz_sheet`, `download_pl_cutout`: the result's
    `file` field is `None` only with `plan=`, when the plan does not execute that
    file and there is no local version. What to do: when executing a plan
    check `result.file is None`.
  - `PlanItem.sheet` -> `PlanItem.unit`, new field `track` (`pl_sheet`,
    `laz_tile`, `cz_sheet`, `pl_cutout`, `cz_cutout`); `PlanItem`/
    `UpdatePlan` in `kartograf.download.plan` (export from `kartograf` unchanged),
    `UpdateMode` in `kartograf.download.fetch`. The plan schema
    stays `kartograf-plan/1`. What to do: `item.sheet` -> `item.unit`;
    switch imports from `kartograf.download.updates`/`manager` to
    `kartograf`.
  - `DownloadManager.download_bbox` removed (D27, erratum 2 of [ADR-003](DECISIONS.md#adr-003-opendata-asc-vs-wcs-geotiff--separating-the-nmt-download-paths)). What to
    do: for an NMT/NMPT cutout in the store — `download_pl_cutout(bbox=bbox,
    horizontal_crs="EPSG:2180", ...)`; for raw WCS (e.g. orthophoto)
    outside the store — `provider.download_bbox(bbox, path)`.
  - CLI `elevation download` (LAZ, CZ and cutouts): instead of `Downloaded to ...`/`Skipped ...`
    one status line per file (`<sheet|cutout path|LAZ file>:
    nowa wersja ...` / `lokalna wersja ...`), for LAZ a summary of
    counters; a file without a cheap signal (TM33, cutouts) gets
    `(bez sprawdzania; --check-updates)`. What to do: switch scripts parsing
    the output to the new lines.
  - Sidecar: `downloaded_at` with microseconds (ordering of two downloads
    in the same second). What to do: ISO 8601 parsers unchanged.
- Versioned store for land cover and HSG ([ADR-036](DECISIONS.md#adr-036-versioned-store) D29-D33):
  - Layout: files `bdot10k_..._teryt_<T>.gpkg`, `corine_<year>_sheet_<sheet_code>.png`,
    `soilgrids_<wl>_<gl>_<stat>_bbox_<coords>.tif`, `hsg_<sheet_code>_<depth>.tif`
    -> spec 3.4 segments with versions: `landcover/pl_bdot10k_gpkg[_<layers>]/teryt/<T>.gpkg`
    (`keep_raw`: `landcover/pl_bdot10k_gpkg_zip/teryt/<T>.zip`, SHP:
    `landcover/pl_bdot10k_shp/teryt/<T>.zip`), `landcover/eu_corine_<year>/...tif`
    (CLMS), `landcover/eu_corine_<year>_preview/...png` (WMS preview without
    credentials), `soil/global_soilgrids_<wl>_<gl>_<stat>/...tif`,
    `hsg/global_soilgrids_<gl>_<stat>/...tif`; under the segment `teryt/<T>`,
    `bbox/<coords>` (EPSG:2180, like cutouts) or the sheet code hierarchy. No
    migration. What to do: download again into the store directory (`--output`)
    and read the path from the status line / `report.files[0].file.path`; delete the old
    files manually.
  - Land cover, SoilGrids and HSG write to the store only:
    `output_path` removed, `output_dir` required, `keep_intermediate`
    removed (the clay/sand/silt inputs are SoilGrids versions in the store).
    The result is a `LandCoverReport`, `SoilReport` or `HsgReport` report
    (the former internal `LandCoverResult`/`LandCoverAreaResult`/`HsgResult`
    are not public). What to do: `download_landcover(product=...,
    output_dir=<store root>, teryt=|sheet=|bbox=|geometry=)` without
    `output_path`, files from `report.files`, raw ZIP in `report.raw`;
    `calculate_hsg(output_dir=<store root>, bbox=bbox, depth=...)`
    returns the raster in `report.files[0].file`, the inputs in `report.inputs`.
    File outside the store: `provider.download_by_*(..., output_path)`
    or `hsg_from_rasters`.
  - Land cover and SoilGrids do not download an existing file again:
    the default mode takes the local version without querying for a release; a signal
    without a cheap check gives `(bez sprawdzania; --check-updates)`.
    `--check-updates`/`--upgrade` check the SoilGrids and CORINE CLMS release,
    `--upgrade` downloads newer content. New versions are labelled with the release
    (`2.0`, `V2020_20u1`); without a release none are created. What to do: to
    download again — `--force` / `update="force"`, for a newer release — `--upgrade`.
  - `download_landcover` does not stop at the first county error:
    `LandCoverReport.failed` contains its `UnitFailure`; the CLI prints
    `Error: <TERYT>: ...` for each error and exits with code 1. What to do:
    check `report.failed` and `report.ok` instead of catching a file exception.
  - `extra.source.raw_file` (BDOT10k `keep_raw`) replaced by
    `extra.source_files` (`name`, `file` = path of the ZIP version relative to
    `--output`, `sha256`). HSG sidecar: `extra.source_files` with `file`,
    `sha256`, `label` of the inputs; `request` = selection (without `bbox` for a sheet).
    What to do: read `extra.source_files[].file` (path relative to
    `--output`) and `sha256` instead of `extra.source.raw_file`.
  - CLI `landcover download` and `soil hsg`: instead of `Downloaded to:` /
    `HSG raster saved to:` a status line per file (path relative to
    `--output`); `soil hsg --output` only a store directory (`.tif` =
    `Error:`), `--keep-intermediate` removed. What to do: switch scripts parsing
    the output to the status lines.
  - `SourceDescriptor.storage_subdir` is always a `str` (land cover:
    segment prefix); `CorineProvider.CLMS_DATASET_UIDS`/
    `CLMS_RASTER_DOWNLOAD_IDS` 2012/2006/2000 changed to identifiers
    from the CLMS catalogue. What to do: nothing.
- Library argument types are checked on input, without conversion
  (STANDARDS 11.2, `kartograf/download/arguments.py`): `download_data`/
  `check_data`, `download_landcover`/`check_landcover` (also the BDOT10k archive
  `year`), `calculate_hsg`/`check_hsg`,
  `download_collection`/`check_collection`, `check_availability`,
  `DownloadManager` and `download_laz_area`/`check_laz_area` raise
  `ValidationError` before the network for a number given as a string
  (`year="2018"`, `timeout="120"`, `workers="4"`, `min_density="10"`,
  `lod="1"`), a non-integer number or `bool` where an `int` was expected
  (`year=2018.0`), a switch other than `True`/`False` (`cutout`,
  `all_campaigns`, `full_sheet`, `keep_raw`, `whole_country`, `force`),
  `timeout <= 0` and `layers` given as a string (`"SWRS,PTWP"` was read
  character by character); `download_collection`/`check_collection`/
  `validate_collection_request` accept `teryt`, `sheet`, `ku`, `format`,
  `scale`, `sheet_system` and `network` only as `str` ([ADR-043](DECISIONS.md#adr-043-plan-e-unit-sheet-and-national-products-on-engines-cd) D5: a code
  given as a number loses leading zeros, e.g. `0208`). Until now some of them worked
  by accident, some ended with a late `ValueError` from `urllib3` or
  `TypeError`. CLI flags unchanged. What to do: pass `int` (`timeout`
  also `float`), `True`/`False`, codes as `str` (`teryt="1261"`)
  and a list/tuple of codes (`layers=["SWRS", "PTWP"]`).
- 0.8.0 UX review, CLI help: `hydro download` has no `--workers`/`-w`
  (an area is one GeoPackage, a national file is one file; the flag changed nothing);
  the `--country` of a collection offers only the countries of the group's products
  and `auto` (`hydro`: `cz`, `auto`; `models3d`: `pl`, `auto`) - `hydro
  --country pl` and `models3d --country cz` are a parser error (code 2) instead of a
  library error. `list-sources` has a `KATALOG` column (directory of files under
  `--output`), and `WYBOR` - the complete set of required flags of the source (`--country`
  also for PL in `elevation`/`imagery`, `--vertical-crs EVRF2007|KRON86`,
  `landcover --year` BDOO and CORINE; `soil`: `--property --depth --stat`).
  What to do: remove `-w`/`--workers` from `hydro download` commands (in a project:
  `project download --workers` works as before); scripts reading
  `list-sources` by columns - take `KATALOG` and the new `WYBOR` flags into account.
- Input errors end the CLI with code 2, not 1 (interface for AI agents, [ADR-046](DECISIONS.md#adr-046-interface-for-ai-agents-json-documents-error-codes-command-catalog-and-mcp-server);
  added to the prepared 0.8.0 release before tagging):
  `ValidationError`, `ParseError`, `UsageError` and a parser syntax error (argparse
  already ended with 2 before). Exit codes: 0 = ok, 1 = source, network
  or disk failure or `ok: false`, 2 = incorrect input data and usage, 130 = Ctrl-C.
  Handlers do not print their own `Error:` nor return 1 for a missing `--output`,
  `--product` and the like: they raise `ValidationError` with `option`, and `main` translates
  it. Error text unchanged apart from three details: `Remedium:` under the
  CRS conversion error is printed by `main` for every command (until now only
  `elevation`/`imagery download`), an unreadable `--plan` file is an input error
  (`option: plan`, code 2), and a plan write error is `Error: <Type>: <text>` (code 1).
  What to do: scripts checking `== 1` should test `!= 0`; 2 means "fix the input
  data", 1 - failures or `ok: false` (code table: [USAGE](USAGE.md) 9.3).
- `AvailabilityReport.to_json()` and `UpdatePlan.to_json()` (the `--plan` file,
  `--check-updates --json`) have `schema` as the first key (until now the last);
  the dataclass field `schema` of both types was replaced by a class constant (`AvailabilityReport(
  schema=...)` and `dataclasses.replace(plan, schema=...)` do not work);
  `UpdatePlan` gained the fields `notices` (notices emitted during the check)
  and `ok` (two new keys of `kartograf-plan/1`), and `UpdatePlan.from_dict` rejects
  an unknown schema. Plans saved by 0.8.0-dev still load. What to
  do: read the JSON files by key, not by position; do not build these
  reports with `schema=`.
- `--json` silences `Info:` and `Warning:` on stderr: the notices are in the
  `notices` field of the document, and `elevation availability --json` stops duplicating them
  (stderr is empty apart from HTTP retry lines). What to do: agents and scripts
  reading stderr read `notices` from the document.
- The CLI parser is built from the command catalog (`kartograf/catalog/commands/`): the
  modules `kartograf/cli/groups/*.py`, the flags in `cli/_args.py` and the functions
  `download_task_arguments`, `_download_arguments`, `collection_task`,
  `area_task_arguments`, `landcover_task_arguments`,
  `soil_download_task_arguments` and `soil_hsg_task_arguments` disappear;
  `kartograf.cli.commands` does not export `format_sheet_info`,
  `format_hierarchy`, `format_children` or `format_descendants` (there is
  `format_sheet(describe_sheet(...))`), `cmd_cache` takes `action`, and
  `cmd_landcover_list_layers` and `cmd_soil_list_layers` replaced
  `cmd_list_layers`. `create_parser`, `main`, `parse_command_line`,
  `removed_command_error` and `_subparsers` (facade) remain. What to do: code and tests
  importing CLI internals use `parse_command(...).options` or
  `create_parser()`; a handler's hand-built `argparse.Namespace` must carry
  `_command_id`; a new command is a declaration in the catalog (STANDARDS 17.2).
- E2E test 2026-10-19 (clean install, all command groups; errata
  [ADR-018](DECISIONS.md#adr-018-threadpoolexecutor-for-parallel-downloads), 036, 040-042, 043-047): behaviour changes of existing commands and
  API.
  - `--bbox` in every command with an area (elevation, imagery, collections,
    landcover, soil, hsg, availability, cutouts, LAZ): coordinates outside the
    EPSG:4326 range (longitude +-180, latitude +-90; e.g. metres with
    `--bbox-crs EPSG:4326`) and a bbox with zero area (`min == max`)
    are a `ValidationError` (code 2, `details.option=bbox`, hint
    about `--bbox-crs` and axis order) before the network; until now `OverflowError`,
    `ValueError`, a query with `inf` or a 1 x 1 px file. `--bbox x,y,x,y`
    (a point) is not accepted. A point (or a line parallel to an axis) in
    `--geometry` selects the sheets, units and pixels it lies in
    (NMT/orthophoto sheets, `boundaries`, `soil download`, `landcover` BDOT10k),
    but the cutout (`--cutout`, PL and CZ), LAZ tiles, `soil hsg` and `elevation
    availability` work on an area: `Error: --geometry: obwiednia
    obiektow ma zerowa powierzchnie ...` (code 2, `details.option=geometry`;
    until now a notice about `bbox`, and `validate_data_request`/`project add` did not
    catch it). What to do: for these commands pass a polygon or
    `--bbox` with a positive area.
  - `--workers 0` and negative values in every command with `--workers` (CLI
    and library: `download_data`, `download_landcover`, collections, LAZ PL
    and CZ, `DownloadManager`, `download_project`) are a `ValidationError` (code
    2, `option=workers`, `... musi byc >= 1, podano N`); until now
    `elevation`/`imagery`/`landcover` and `DownloadManager` silently
    accepted 1. What to do: pass `--workers >= 1`.
  - `--check-updates` and the plan (`check_data`, `project download
    --check-updates`) treat a sheet without data in the sheet index like a
    download: it is a data state, not a plan item (until now `check_failed`
    and code 1). An area with coverage gaps gives code 0 and `Warning: GUGiK nie
    ma danych dla N z M arkuszy ...` (`no_coverage_some`); no data
    in any sheet is a `NoCoverageError` (`no_coverage`, code 1);
    sheets with data only outside the year range give one `year_out_of_range`
    for all sheets (until now `check_failed` per sheet); `check_failed`
    remains for sheet index failures. `DownloadManager.check_sheets(sheets, *,
    on_no_coverage=None)`. What to do: code reading `check_failed` from the plan
    as no data checks the `Notice` `no_coverage_some` and the error codes.
  - `failed[].kind` in `kartograf-download/1` (`UnitFailure.kind`):
    a single `--sheet` without a record is `no_coverage` (until now `download`),
    the new value `year_out_of_range` (code `YearRangeError`) for a year
    conflict also in LAZ and `--country auto` (until now `download`/`country`).
    What to do: code comparing `kind` with `download` handles the new values.
  - `--country auto` in collections (`boundaries`, `cadastre`, `names`,
    `maps`, `geodesy`): partial success (a country with errors alongside a country without
    errors) ends with code 0 and a `Warning:` `auto_partial_success` (the same
    rule as `elevation` and `imagery`; until now code 1), the entries remain
    in `failed`, and the CLI prints `Error:` as before; code 1 remains for an explicit
    `--country`, a single country and failure of all countries. A country without
    area units or with a failed units query does not abort the
    task (until now `Error:` without downloading the second country). What to do:
    scripts checking code 1 for partial success read `failed`
    and `notices`.
  - Exit code 143 and error code `terminated`: SIGTERM in the CLI acts like
    Ctrl-C (until now the process died without a message); 130 remains for SIGINT.
    What to do: a script handling codes 0/1/2/130 adds 143.
  - Store reading: `Sidecar.unit` of a LAZ tile is its sheet code
    (`extra.tile_sheet`), not the task area `<coords>` from `request.bbox`
    (until now `iter_store(units=[unit])` did not find the tile), and the tile's
    `file_footprint` takes the outline from the LAS header (without a readable
    header: `None`, not the task area); in a segment of sheets only
    (ZTM) the bare number (`0510`) is a sheet, not a TERYT. Sidecar format
    unchanged. What to do: code grouping tiles by `Sidecar.unit` gets the tile
    sheet codes instead of a common area.
  - `link_target(sciezka)` and `linked_version` for a file with the content of a version
    that is not a link (an independent copy, e.g. after `rsync -a` without
    `-H`) return that version (until now `None`); a download turns such a copy
    back into a link to the same version, never another. What to do:
    code computing "space saving" from `link_target` checks the link count
    (`os.stat`) separately.
  - `file_footprint` no longer raises `TransformUnavailableError`/
    `TransformError`: a source whose envelope cannot be safely
    converted to WGS84 is skipped and the next one decides (task
    bbox, sheet code, header, unit), and when none remains - the
    result is `None`. Until now the first error aborted the call
    (`names` entries `geographic`/`world` and `boundaries` `special`
    with `request.bbox_crs` = `OGC:CRS84`, PROJ 9.8.1). What to do:
    code wrapping `file_footprint` in `try/except TransformError`
    can remove it; `None` means "no reliable outline".

### Removed

- Dead and duplicated code (cleanup of 2026-11-14). No command, option, document,
  MCP tool or name of `kartograf.__all__` changes; the deprecated aliases of
  `LandCoverProvider` (`source_url`, `download_by_teryt`, `validate_teryt`) and the 0.7.x
  `kampanie/` detection stay (public, used by Archiwista).
  - Internal code without a caller in the package, with the tests that only exercised it:
    `catalog.build.build_list`, the test hooks `catalog.build.clear_caches` and
    `catalog.tools.clear_caches` (the tests clear the `functools.cache` themselves),
    `core.parser_tm33.find_tiles_tm33_for_bbox` with its message, `download.storage.prune_empty_dirs`,
    `landcover.manager.corine_year_choices`, `LandCoverManager.get_available_providers`, the
    constants `catalog.shared.READ_ERRORS` and `core.parser_2000.SHEET_DIMENSIONS_2000`, the
    wrappers `GugikProvider._get_opendata_url` and `GugikOrtoProvider._get_opendata_url` (the tests
    call `_resolve_sheet`) and `transport.atom.atom_index` (a wrapper of the index reader that only
    the tests called; they keep it as a helper of their own).
  - Descriptor fields nothing read: `SourceDescriptor.tile_scheme` with the class `TileScheme` and
    its three messages, `AccessChannel.server_reprojection` and `CountryProfile.dataset_keys`
    ([ARCHITECTURE 3.1](ARCHITECTURE.md#31-sourcedescriptor-and-storage_subdir-templates) and 5).
  - The unused parameters `south` and `east` of `Parser2000._apply_quadrant`.
- Duplicates merged into one implementation: the PL-2000 sheet search uses the bbox intersection
  of `core.sheet_parser` (`_bboxes_intersect_2000` was a copy, and so were its tests); the CUZK
  sheet index and the RUIAN query share `core.bbox.validate_extent` (a bbox of positive area,
  `core.invalid_bbox`); `download.fetch.local_only` returns the linked local version of a
  position left out of a plan (and of the `unchecked` units of a collection) in place of five
  private copies (collections, land cover, HSG, CZ contours, CZ orthophoto) and three inline
  ones (PL cutout, CZ cutout, image cutout).

### Fixed

- A downloaded NMT/NMPT grid whose cell size differs from `resolution_m` of its index record is
  no longer stored ([ADR-060](decisions/0060-grid-cell-size-against-the-index-record.md)): GUGiK serves 1 m grids under 81 records of
  the NMT 5 m index (campaigns 75114, 74964, 75108, 76742, 76597), and Kartograf stored them in
  the 5 m segment. `verify_cell_size` reads the `.asc` header (`cellsize` of any case or
  `dx`/`dy`, any float form) or the GeoTIFF transform before the file becomes a version or a
  plain file and compares it within 1 mm. A mismatch is the new `ResolutionMismatchError`
  (registry code `data_error`, exit code 7, reason `resolution_mismatch`, `details` `sheet`,
  `campaign`, `url`, `declared_m`, `found_m`; exported from `kartograf`): a failed unit of the
  sheet (`failed[].kind` `resolution_mismatch`) with no version, link, sidecar or plain file;
  its hint names `--year`/`--max-year` and the other years of the sheet when known. Stores
  filled before keep such grids. `verify_sheet_extent` reads `dx`/`dy` headers too.
- `run_command("project add", ...)` and the MCP tool `kartograf_project_add` give
  `add_project_task` the options of the task as library arguments, as `kartograf project add`
  does (request of Archiwista; [ADR-052](decisions/0052-command-catalog-documents-and-mcp-server.md) erratum 3): a task with a box (`bbox` with `bbox_crs`, the
  JSON form of the call and of `kartograf commands schema`) passed `validate_command` and was then
  refused with `option 'bbox_crs' does not belong to the task`, because the options reached the
  function unconverted. The three share `kartograf.project.commands.task_arguments`;
  `tests/integration/test_commands_catalog.py` compares the task with the one the CLI writes.
- A validation error reaches a Polish reader in Polish ([ADR-053](decisions/0053-message-catalog-and-english-machine-output.md) erratum 2):
  `validate_command("elevation download", {..., "year": 1800})` and the CLI with `--lang pl`
  said `--year must be an integer 1900..2100, got 1800`, because the year bounds were renamed
  with `str(e).replace(...)`; `--year` with `--min-year` was Polish in English output. The same
  held for the plan document of a call, a TM33 tile, the per-country suffix of a PL option, the
  settings errors of `check_config` (`nogat.toml`, `KARTOGRAF_LANG`), `--inject`, the tool
  families, the guide format and `output_dir` with `storage`, and English output joined the
  LAZ flags with the Polish `i`. Every text and hint of a `ValidationError` (and its
  subclasses) is now a catalog message; `tests/unit/test_messages.py` refuses plain text there
  and breaks each option of each catalog example to check the error of `validate_command`.
- Every example of the catalog is the line `format_command` writes for its call, the order of
  the flags too (AGI-2.1), so a tool that exchanges command lines compares them as text
  (request of Archiwista). The second example of `project add` wrote the flags of its data
  command as declared, `kartograf project add gleby soil hsg --sheet N-34-130-D --depth 0-5cm`,
  while `format_command` writes them in the order of the parameters; `kartograf-commands/1`,
  the `--help` of `project add` and the hints that quote it now say `... soil hsg --depth 0-5cm
  --sheet N-34-130-D`. A contract test reads every example of `kartograf-commands/1` back and
  compares the line `format_command` writes with its text.
- A plain plan (`--check` with `--output-dir`, `check_*(output_dir=)`, MCP `check`) keeps a
  position whose source could not be checked as `check_failed`, as the store does (DEV-19.10,
  [ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 6 erratum). `plain_items` judged it as a target: the status `missing`, the
  action `write`, the error left only in `error`, so with the sheet index unreachable the plan
  was `ok` and exited 0, while the plan of the store and the plain run exited 11 (found by the
  final integration run of the data output; Hydraulik's `terrain --check` relied on it). The
  position now keeps its status and error and has no `action`, `path` or `reason`; the plan is
  not `ok` (exit 11, or 10 beside positions that are fine), its unit in `items[]` is `failed`
  with `source_unavailable` and the reason `check_failed`, and the CLI line is `nie udalo sie
  sprawdzic: ...` (`could not check: ...`). The other positions are judged as before.
- `kartograf-mcp` writes nothing but protocol messages to stdout, also when the client leaves
  (the stdio transport of MCP). While the server serves, the SDK points file descriptor 1 at
  stderr, so a `print` of the library goes there; but a client starts the server without
  `PYTHONUNBUFFERED`, so stdout is block-buffered, and the text that Python still held was
  flushed at exit, after the SDK had restored the descriptor: a line that is no JSON-RPC message
  reached the client. The server flushes stdout before the SDK restores it, as Hydrolog does,
  and the text goes to stderr (found by the final integration run of the data output). The
  stdio test starts the server without `PYTHONUNBUFFERED`; it passed only where the shell had
  set it.
- A store root that a write refuses is the error of the command, not the failure of every unit
  (DEV-19.13, DEV-19.14, AGI-4.3, [ADR-054](decisions/0054-data-output-plain-mode-store-and-default-root.md) decision 8). A root with the layout of a store and no
  marker (`store_unavailable`, `no_marker`), a root that holds other files (`conflict`,
  `not_empty`) and a root that lies in, holds or has below it a store of any tool (`conflict`,
  `nested_store`) was met by the first unit of work, after the index of the sheets had been
  asked, and a list of sheets fetched in parallel reported it as one failed unit with the code
  `source_unavailable` (kind `download`, exit 11): the registry code, the reason, the hint and
  the exit code (8 or 4) were lost (found by Retman). Now every track looks at the root before
  any request: the sheets (one, a list, an area), the LAZ tiles, the PL and CZ cutouts, the CZ
  sheets, LAZ, orthophotos and contours, the collections, land cover, soil, the HSG and
  `project download` (`kartograf.output.guard_store`, called by `writing` and by the public
  methods of `DownloadManager`, `LandCoverManager` and `HSGCalculator`; `download_data` and
  `download_collection` judge the request first, so an invalid one is still a
  `validation_error`). The error document is the last line of stderr and the exit code is the
  registry's. An `output_dir` that is, or lies in, a store is refused the same way before the
  index is asked (`conflict`, `output_in_store`, `details.paths` the directory). `--check`
  (`check_*`, `check_command`, MCP `check`, `DownloadManager.check_sheets`,
  `LandCoverManager.check`, `HSGCalculator.check_hsg`) lists a root that is a `conflict`
  instead of raising, as IMGWTools does for `nested_store`: one position of the new track
  `store` with the action `conflict`, the `reason` (`nested_store`, `not_empty`), the root as
  `path`, `error` with the text and the status `unverifiable`; the plan is `ok` (exit 0) and
  asks nothing. The plan of a root without its marker still fails with `store_unavailable`, as
  the run does. `check_project` lists a `conflict` entry (`FileCheck.status`) of every selected
  task. `Track` has the value `store`, `PinStatus` the value `conflict`, and
  `kartograf.marker.store_refusal`, `kartograf.output.guard_store`,
  `kartograf.output.directory_refusal` and `kartograf.download.plan.refusal_plan` are new.
- UX review 0.8.0 messages: an unknown flag reported by a command
  (its `usage`) with the list of commands that have it and a hint about common
  mistakes (`landcover --source`/`-s` -> `--product`, `soil download
  --product` -> `--property`, `hydro --sheet`); `--bbox -447000,...` after a
  space works without `=`; a missing selection lists the product's choices in the task's country
  (HY-NET CZ without `--teryt`/`--ku`/`--sheet`, control networks with the values of
  `--network`, CORINE and SoilGrids `--sheet, --bbox albo --geometry`);
  flags instead of registry keys (`--sheet-system`, `--keep-raw`,
  `--teryt`) and the product name in "nie dotyczy"; CZ `landcover` sources
  with a PL sheet code and a 2-digit `--teryt` of BDOT10k with a hint; `--layers` case-insensitive;
  sheet systems as `PL-1992`/`SM5`; correct inflection of numerals
  ("2 pliki", "dla 1 arkusza", "Pobieranie kafli
  LAZ"); the "no features in the area" error gives the task area in the user's
  CRS.
- LAZ PL `--sheet`: tiles are selected from the sheet frame (a rotated
  quadrilateral in EPSG:2180), not from its envelope, and a tile must reach into the area deeper than
  1 m (`tolerance_m`): neighbours touching the frame at an edge or
  a corner (GUGiK frames rounded to 1 cm) and a tile reaching
  into `--bbox` by millimetres are not downloaded. The example from [USAGE 1.1](USAGE.md#11-nmt-nmpt-orthophoto-laz-poland) (`--sheet
  N-34-130-D-d-2-4`) downloaded 13 tiles (1.83 GB) instead of 4 (575 MB), a 1:5000
  sheet - 6 tiles instead of 1 (live test 2026-10-16). The same in
  `elevation availability --product laz --sheet` (field and frame tiles).
  Library: `download_laz_area`/`check_laz_area(sheet=)` (exactly one
  of `bbox`/`sheet`, like `download_cz_laz`), `select_tiles(frame=)`,
  `select_newest_cover`/`select_all_intersecting` with the frame as an EPSG:2180
  polygon, `select_all_intersecting(tolerance_m=)`. The `Info:` about skipped
  tiles lists only tiles covered by newer ones; tiles outside the area
  stay in `superseded` with the reason `outside`.
- `--check-updates` (and `check_data`, `check_*`, `check_landcover`)
  always queries the source: the metadata cache is opened in refresh
  mode (read skipped, entries written anew) in every path.
  Previously PL sheets (NMT/NMPT/orto), archives, 100 m NMT files, collections,
  CZ LAZ, CZ sheets and land cover answered from the cache (TTL 7 days) - also
  offline `aktualne`, and a new flight published in the meantime was invisible
  (live test 2026-10-16). Without network the check now ends with
  `Error:`. `--upgrade` (`update="upgrade"`) queries the source in the same way (cache
  in refresh mode, `fetch.refreshes_cache`) - a new flight is visible
  without a prior `--check-updates`. The default download reads the cache as
  before.
- PL cutout `--cutout` entirely outside land (PRG mask: sea, abroad)
  ends with an `Error:` (code 1, `NoCoverageError`) before the first WCS
  request, with no version in the store - like the sheet mode. Previously 6 WCS requests
  (30 s), a 16.8 MB file of pure nodata and code 0 with a `Warning:` (live test
  2026-10-16). `Warning: wycinek w calosci nodata` remains for WCS with no
  data on land.
- HSG `--summary`: task area statistics - header `Statystyki HSG
  obszaru zadania (grupy: % powierzchni z danymi)`, group lines with a description
  in Polish, `Brak danych: <percent>% obszaru zadania (<ha> ha)` and `Obszar
  zadania: <ha> ha`; previously a 2 x 2 km bbox with 19 of 104 pixels with data
  gave just `Grupa B: 100.0%`, and then 420.91 ha of the "whole area" (the whole
  SoilGrids raster reaching beyond the bbox, live test 2026-10-17).
- PL image cutout entirely 0,0,0 (`imagery download --cutout`,
  `download_image_cutout`): true orto outside the service's cities, `high`
  orthophoto outside 10 cm areas and `standard` without an orthophoto ends with an
  `Error:` (code 1, `NoCoverageError`, in `download_data` the PL failure
  `no_coverage`) with no version in the store - like the PL cutout outside land;
  the message gives the cause and remedy (`zmien --bbox`, with `high` also
  `uzyj --coverage standard`). Previously a black file was a new version
  with `extra.all_nodata` and a `Warning:` (true orto with a nested bracket;
  live test 2026-10-17, Krakow, 19 s). The service does not publish the cutout
  extent, so the image is downloaded and checked before the version is saved;
  `ImageCutoutResult.notices` no longer contains `all_nodata`.
- 3D mesh `--bbox` (and every WFS index tile product) without `--check-updates`/
  `--upgrade` does not query the index a second time in the same area: the area
  records are in the metadata cache (TTL like the PL sheet indexes), so
  a run with local tiles works without network. Previously 3 WFS attempts
  `SkorowidzModeleSiatkowe3D` and code 1 offline (live test 2026-10-17).
  `--check-updates`, `--upgrade` and `--force` query the index as before.
- `update="check"` in the download function points to the plan function of that track
  (`uzyj check_landcover()`, `check_soil()`, `check_hsg()`,
  `check_image_cutout()`, `check_data()`, `check_collection()`, ...);
  previously always `check_sheets() albo check_*()`.
- `python -m kartograf.cli.commands` no longer prints the `RuntimeWarning` of the `runpy`
  module (the `kartograf.cli` package imports `main` only on use).
- A failure of the GUGiK WFS sheet index in the `--check-updates` line ends with the fact
  `- wynik bylby niepelny`, without `ponow pobranie` (the check downloads nothing;
  live tests 2026-10-16/17). The `ponow pobranie` remedy is added only by
  download summaries; previously a summary of several sheets had it
  twice, and the warning `skorowidz GUGiK niedostepny - uzyto lokalnej
  wersji` advised repeating the download even though the file was in place.
- Project: recreating a missing pinned version with a matching SHA-256
  writes the bytes under the pinned version (`version`, `label`; hard link
  and sidecar with the pinned label) - the manifest does not change. Previously
  recreating on another day changed `version`/`label` of tasks with a
  download-date label (a manifest change without a data change).
- Documentation: [USAGE 7](USAGE.md#7-known-issues-and-limitations) - the cost of confirming hard links on an SMB share without
  `serverino` (full file read on every run; no shortcut
  in the code) and SoilGrids zeros in masked areas (GeoTIFF without a NoData
  tag; HSG treats them as no data).
- Documentation: [USAGE 7](USAGE.md#7-known-issues-and-limitations) - the Krakow 2021 oblique orthophoto has its own CRS description
  without an EPSG code in the GeoTIFF (GDAL guesses EPSG:32634); the file CRS is EPSG:2178
  as in the sidecar, with a workaround that does not change the file.
- CLI (live test 2026-10-16): `kartograf` and `<group>` without a command
  print help to stderr with exit code 2 (previously 0 - a script with a mistake
  "passed"); Ctrl-C ends with `Error: przerwano (Ctrl-C)` and exit code 130
  instead of a traceback; `--check-updates --plan` to a non-existent directory
  = `Error:` before the network (previously after the whole source check); without files
  (LAZ WFS failure) there is no `Nowe: 0, ..., bledy: 0` summary contradicting the
  `Error:` line; HTTP request retries are `Warning:` lines with a short
  cause (`HTTP 503`, `przekroczony czas odpowiedzi`, `brak sieci albo
  DNS`, `zerwane albo odrzucone polaczenie`) instead of the raw urllib3
  exception (approx. 500 characters); the full exception is in the cause chain
  (`KARTOGRAF_DEBUG=1`).
- SM5 sheet codes with two letters (99 As sheets, `AS22`...`AS94`):
  `detect_system("AS91")` returned the PL-1992 system (fallback of the pattern
  `^[A-Z]{4}[0-9]{2}$`), so `--sheet AS91` (DMR 4G) ended with a PL
  sheet code error. Now `cz_sm5` (`^[A-Z]{2}(?:[A-Z]{2})?[0-9]{2}$`, directory
  `AS/91`) - also for CZ DMR and orthophoto.
- CORINE CLMS 2012/2006/2000: dataset UIDs and the raster `@id` did not exist
  in the CLMS catalogue (`items_total: 0`); corrected according to the catalogue. The CLMS download
  with credentials has not been verified live.
- `soilgrids hsg --bbox ... -o <dir>` wrote `hsg_bbox_<depth>.tif`
  without coordinates — two areas overwrote one file. Now
  `hsg/global_soilgrids_<gl>_<stat>/bbox/<coords>.tif`.
- PL sheets downloaded in parallel (`workers > 1`): the result (`DownloadResult`
  list, `files`) and messages (e.g. the list of sheets without GUGiK data)
  are in order of submission, not completion - the same task always gives the
  same report (detected by the CLI = API consistency test).
- `--check-updates --plan FILE` with a FILE directory that does not exist:
  `Error: nie udalo sie zapisac planu <FILE>: ...` (code 1) instead of
  `Error: FileNotFoundError: ...` with the `KARTOGRAF_DEBUG` hint
  (live verification 2026-10-12).
- `landcover download --format` with a source other than bdot10k ends with an
  error (previously it was silently ignored); `download_landcover`/`download_soil`
  without a required source option (`year` CORINE, `property`/`depth`/`stat`
  SoilGrids) or
  with a BDOT10k-only option (`format`, `layers`, `keep_raw`) for another source
  gives `ValidationError` with the CLI text (previously `TypeError`). Without
  English and duplicate log lines on stderr (`No data for ...`,
  `Failed to download ...`, CORINE preview, `Zapytanie WFS GUGiK ...` LAZ,
  logs duplicating `Notice`, BDOT10k county failures): the cause of the failure
  is in the error text (`Error:`, the `failed` field of the result).
- A "no coverage" entry in the metadata cache written before 0.8.0 (a message
  or hint with Polish characters or the dash `—`) aborted the
  download with the error `Tekst komunikatu musi byc zapisany w ASCII` (e.g.
  `kartograf elevation download --sheet N-34-130-D --resolution 5m ...` with a cache
  from 0.7.x). Such an entry is now treated as a missing entry and the sheet index is
  queried again. What to do: nothing (optionally `kartograf cache clear`).
- `landcover download --check-updates --keep-raw` printed two
  identical plan lines (`0208: do pobrania`) for GPKG and the raw ZIP of the
  same TERYT. The plan lines of `landcover download`, `soil download` and `soil
  hsg` now label items with the path under `--output`, like the status lines
  (`landcover/pl_bdot10k_gpkg/teryt/0208.gpkg: do pobrania`, `soil hsg`:
  instead of `clay <coords>` / `hsg <coords>`). What to do: scripts parsing the plan
  lines of these commands read the path (the JSON plan file is unchanged).
- `--bbox-crs EPSG:2176-2179` (PL-2000 zones) with `--sheet-system 1992`
  ended with `Error: Nieobslugiwany CRS: 'EPSG:2177'. Obslugiwane:
  EPSG:2180, EPSG:4326`, even though the CRS is on the `--bbox-crs` list.
  `find_sheets_for_bbox(..., sheet_system="1992")` now accepts the same
  Polish CRSs as PL-2000 (EPSG:2180, EPSG:4326, EPSG:2176-2179); CZ CRSs
  are converted earlier by `download_data` in the pinned operation.
- Sheet download progress with several campaigns (`--all-campaigns`,
  `--full-sheet`): previously the `nowa wersja`/`lokalna wersja` lines appeared
  only after the whole task. The library reports `DownloadProgress` events
  `campaigns` (list of the sheet's flights: `lokalna`/`do pobrania`) and `campaign`
  (before downloading each flight, `k/n`); the CLI prints `  Kampanie <sheet>
  (do pobrania k z n): ...` and `  Pobieranie <sheet> <label> (k/n)...`.
  `--upgrade --plan` for PL sheets reports progress like a regular download.
- Download progress of BDOT10k counties of an area (`landcover download --bbox/
  --sheet/--geometry`, also the `--year` archive): previously no progress at all
  until the end of the task. `download_landcover(on_progress=)`
  reports `DownloadProgress` per county like the sheet list (`sheet` = TERYT:
  `downloading` just before the transfer with `--workers 1`, then `completed`/
  `skipped`/`failed` in completion order); the CLI and `project download`
  draw the same bar as for sheets. A single `--teryt`, CORINE and SoilGrids
  unchanged (one file).
- The progress bar of the sheet list (and BDOT10k counties), whose last
  unit was `o` (local version), did not end the line: the first status
  line was appended to the bar (live verification 2026-10-15). The bar
  line is now closed before status lines and `Error:`.
- The hard link sidecar (`<file>.meta.json` of the standard path) after a write
  failure stayed stale and described the previous version ([ADR-030](DECISIONS.md#adr-030-campaign-strategies-newestall---min-year-and-the-kampanie-layout-with-a-hard-link) M-8). It is now
  removed (a warning in the log), and the next run recreates the
  hard link and sidecar (ADR-030 erratum 10).
- Orthophoto documentation ([SCOPE](SCOPE.md), [PRD](PRD.md), docstring of `gugik_orto.py`):
  resolution "according to campaign (e.g. 25 cm, 10 cm)" instead of a fixed 25 cm
  (README corrected earlier).
- E2E test 2026-10-19, interruption: Ctrl-C with `--workers >= 2` stops the
  download. The queue (PL sheets, collections, BDOT10k counties, PL and CZ LAZ
  tiles) is cancelled, running transfers stop after the current chunk
  (also the BDOT10k package), and units unfinished before the interruption are
  neither downloaded nor committed; previously the command waited for the whole queue
  and committed it (12 BDOT10k counties, 6 RCN counties, 3 orthophoto sheets
  after Ctrl-C). Exit code 130 and `kartograf-error/1` `interrupted` as with
  `--workers 1`; versions committed before the interruption remain.
  SIGTERM (`timeout`, `docker stop`) in the CLI acts like Ctrl-C: cleanup of the
  `versions/.incoming/` directory, `Error: przerwano (SIGTERM)` or
  `kartograf-error/1` with code `terminated`, exit code 143 (previously the process died
  without a message and left leftovers). The MCP server does not intercept SIGTERM
  (default termination; `.incoming` is cleaned after 24 h). Known limits:
  a request blocked on the network ends with a timeout, probe pools
  (`check_year_range`, HEAD of sizes, `availability`) wait for running
  requests.
- E2E test 2026-10-19, hard links on an SMB/cifs share without `serverino`
  (standard path and `full_sheet/`): the hard link does not fall back to an
  older flight when the file was read a moment earlier (another program,
  previous run). The cifs client then reports `st_nlink` = 1 for
  a few seconds, and confirmation required `st_nlink >= 2` of both files, so the
  path was taken as unknown and was repointed to the selected flight (e.g.
  `--max-year 2022` right after a download with `--full-sheet`, without Warning/Info).
  The same cause gave `link_target` = `None` alternating with the result
  and a needless write (hard link replacement, rewritten sidecar) on `lokalna
  wersja`. Confirmation without stable inodes is now based on
  content (size and SHA-256 from the version sidecar), without the hard link
  count (`links._hold`); local disk and shares with stable inodes are
  unchanged (see the `link_target` change of an independent copy in the BREAKING section).
- E2E test 2026-10-19, stderr consistent with the `--json` contract ([USAGE](USAGE.md) 9.2)
  in a clean installation: the pyproj warning `Best transformation is not
  available` (CUZK PROJ grid; availability CZ/auto, `--bbox-crs
  EPSG:3045`, TM33 warp, CZ cutout) is not printed (filter only around
  `TransformerGroup` in `transform/crs.py`); library logger records
  (`Pominieto wersje o niezgodnym sha256`, `Pominieto wersje bez
  czytelnego sidecara`, sidecar write errors) are not raw lines -
  in the text they have the prefix `Warning:`/`Error:`, with `--json` stderr stays
  empty (except HTTP retries and `KARTOGRAF_DEBUG`); a CLMS task error
  via proxy carries the cause (`Zadanie przez proxy nie powiodlo sie:
  ...`) instead of the `Proxy request failed` line on stderr.
- E2E test 2026-10-19, CORINE: the WMS preview works for 2012, 2006 and 2000
  (the year's raster layer from the EEA service GetCapabilities; previously
  `LayerNotDefined`); a fully transparent image (1990 for Poland,
  an area outside Europe) is a `NoCoverageError` without writing a version (previously an empty
  version); a year error names the flag (`--year 2019: niedostepne dla
  --product corine; dostepne: ...`); `Warning` `corine_preview` with a reason
  when `CLMS_CREDENTIALS` is set but unusable (proxy `/health`
  returns `credentials_error`, without the variable value).
- E2E test 2026-10-19, SoilGrids and HSG: `--property ocd` works (release
  taken from the `clay` map: `ocd.map` has no release in its title); a window smaller than
  a pixel is expanded to one pixel (previously HTTP 400); an all-zero raster
  (except `cfvo`, where 0 is a value) is a `Warning` `all_nodata`
  and `extra.all_nodata`, HSG without any class likewise; the USDA triangle
  classification does not round (values on g/kg boundaries by rules
  in float64, not float32; removed dead `HSGCalculator.
  CONVERSION_FACTOR`).
- E2E test 2026-10-19, BDOT10k: an area (`--bbox`, `--geometry`)
  is subject to the 100 files / 10 GB limit like collections, also the `--year`
  archive (previously without a limit); `--layers` rejects an unknown or empty code
  before the network (code 2,
  `option=layers`, `allowed`; previously only after the download), a class
  absent from the county package is an `Info` `classes_absent` (like BDOO), the absence of
  all classes is a county `NoCoverageError` (previously a county
  `DownloadError`); the description of class `PTWZ` corrected ("Wyrobiska i zwalowiska").
- E2E test 2026-10-19, collections: `Info:` `unit_list` names at most
  10 units (`a, ..., j i 3874 inne`, `notices.names_text`); a 3D mesh
  with an area over the limit no longer prints a 120 KB line. The CZ cadastral map
  by area: KU by RUIAN (also an empty response) in the metadata cache
  (TTL 7 days; `--force`, `--upgrade` and `--check-updates` query the service),
  so a repeat works without the network (previously code 1 after 3 attempts).
- E2E test 2026-10-19, `elevation availability`: an area without PL land (territorial
  sea, outside the state border) has `complete: true` (the invariant
  `complete <=> full_m2 == land_m2` holds), but `Info:` `no_land`,
  the column KOMPLET `brak ladu` and a footer without a download hint (previously
  `tak` and `Pobranie ...` for 0,00 ha). An empty LAZ tile selection
  after `--min-density` names the flag, the number of rejected tiles and the highest
  nominal density (`LazTileSelection.below_density`).
- E2E test 2026-10-19, project and cache: `project download --force`
  repairs a corrupted pinned version (different size, SHA-256 or
  sidecar; previously `bez zmian` and `verify` still reported it corrupted): it sets it aside into
  a hidden directory `.<label>_<sha8>.corrupt-<time>` (nothing is
  deleted) and downloads again, the same bytes return under the pinned version
  (`odtworzono`, manifest unchanged), and `status` and `verify` give the same
  repair description. A manifest with an editor BOM is read; `--project`
  pointing to a file gives a readable error; `--check-updates --plan DIRECTORY` is
  `invalid_input` before the network; `--upgrade --plan` with no items to
  execute prints `Info:` (does not stay silent); the hint after `project init`
  `NAZWA <group> <command> ...`. `cache stats` and `cache_disabled` do not
  call the cache "unreadable" when it cannot be opened or written
  (read-only directory, full disk, a directory in place of the file) -
  the hint concerns permissions, not `cache clear`; `cache clear` without a database
  file says there is nothing to clear.
- E2E test 2026-10-19, availability and messages: `--country pl|cz` with `--bbox`
  or `--geometry` outside the country envelope is code 2 also in `elevation
  availability` (as in `elevation download`; previously `Brak arkuszy` or
  `obszar 0,00 ha`, code 0). Other message fixes: a non-existent
  voivodeship in `--teryt` says the code does not exist and gives the list;
  `--whole-country` without a country names the product's countries (hydro: only
  `--country cz`); `Info:` about 80-95 s only for `names --product
  geographic`; `boundaries` help: 44 kinds of special boundaries
  in the area result; correct `llms.txt` (`landcover list-layers --product
  bdoo --json`, `soil list-layers --json`, MCP tools of all collection
  groups).
- E2E test 2026-10-19, round 3 (after the second live verification):
  `file_footprint` returns the footprint of entries in `OGC:CRS84` (PRNG, special
  PRG boundaries): CRS84 and EPSG:4326 are the same WGS84 longitude/latitude,
  so the envelope is the same numbers without an operation, and `build_pinned_transform`
  accepts an axis swap of the same CRS as exact, also when PROJ 9.8.1
  reports its accuracy as unknown (-1). The year-range hint changes the
  boundary that blocks (`--min-year 2023 --max-year 2024` with data
  from 2022: `--min-year 2022`, previously `--max-year 2024`, the flag from the call);
  for `--year YYYY` the one-sided flags remain. The `Przyklad:` block in input
  errors matches the country and call mode (new catalog examples: PL
  NMT `--bbox` as sheets and as a cutout, CZ LAZ with `--model`, PL orthophoto
  `--bbox` as sheets, CZ orthophoto `--bbox`; the example chooses the mode by
  `--cutout`). The `ocd` sidecar has `extra.edition.source_property` = `clay`
  (the release comes from the `clay` map, its title and url in `extra.edition`).
  BDOT10k and collection area limit: up to 100 files the size of each
  is measured by `HEAD`, so the 10 GB limit is exact (an area of 69 counties is
  2.87 GB and rightly passes); above 100 files the refusal is decided by
  the count, and the size in the message is only indicative (average of 5 files,
  for 378 counties 6.4 GB against 18 GB actual).
- PL-2000 sheets of a bbox across a zone boundary ([ADR-055](decisions/0055-pl2000-zones-by-powiat.md)): `find_sheets_for_bbox(..., "2000")`
  took the zones as longitude strips and returned the whole grid of every zone whose strip the
  bbox touched, so a map drew two grids over each other and a `--sheet-system 2000` download
  asked for both (19.3-19.7 E x 51.95-52.05 N: 228 + 228 sheets 1:2000, 862 pairs of sheets of
  different zones overlapping). A zone is now the area of its powiats: § 22 of the regulation on
  the national spatial reference system (Dz.U. 2012 poz. 1247) gives a powiat that 16.5, 19.5 or
  22.5 E cuts to the zone of its larger part; the 73 cut powiats come from GUGiK PRG
  (`_data/pl2000_zones.json.gz`, `_data/pl2000_powiat_zones.json`, built by
  `scripts/build_pl2000_zones.py`). Each zone's sheets are listed only where they meet its area
  (the bbox above: 214 zone-6 and 29 zone-7 sheets 1:2000); a bbox inside one zone and the
  nominal strips outside Poland give the former result. A point on a zone boundary still gives
  one sheet: the zone of its powiat (Łódź at 19.5 E: zone 6), on a meridian outside Poland the
  east zone.

#### Windows and macOS portability

The macOS (1) and Windows (121) failures of CI run 41597405023, fixed before the release.

- `FileStorage.write_atomic` overwrites an existing file on Windows: it moved its temporary
  file with `Path.rename`, which raises `FileExistsError` there when the target exists;
  `Path.replace` overwrites on every platform.
- The store size of `config show` counts a hard-linked version file once on Windows
  (`config._tree_size`): `os.DirEntry.stat()` leaves `st_nlink`, `st_ino` and `st_dev` at 0
  there, so every name of the file was counted; the size walk reads them with `os.stat()`.
- A `kartograf-plan/1` document names its store as a POSIX path (`download/plan.py`,
  `store_id`): `root`, `output_dir` and the name and unit of a refused store root were
  `str(Path.resolve())`, so on Windows a plan said `C:\...` while every other document says
  `C:/...` (`Path.absolute().as_posix()`).
- `details.path` of an `io_error` document is a POSIX path (`error_report._io_path`): it was
  `os.fspath(filename)`, a native `C:\...` (or `\p` for `Path('/p')`) on Windows.
- `scripts/generate_errors.py` pipes UTF-8 to ruff: subprocess text mode used the locale
  encoding, and cp1252 of Windows wrote the section sign of the module as a byte ruff refuses
  (exit 2).
- `ensure_dir` (`download/versions.py`) retries a directory that a cleanup is still removing on
  Windows: such a directory is "delete pending" until its last handle closes, and creating it
  or a directory in it raises `PermissionError`, which only `FileNotFoundError` and
  `FileExistsError` were retried for. The five attempts now pause 5 to 40 ms (doubling); a
  denial that lasts is raised by the last attempt.
- The lock moves `opentelemetry-api` (a dependency of the `mcp` extra) from 1.45.1 to 1.45.2,
  which fixes CVE-2026-126360; the dependency audit of CI (`pip-audit --strict`) failed on it.

#### Water management plan data of PGW Wody Polskie (ADR-059)

- A size from `HEAD` is the length of the file: a `Content-Length` of an answer with a content
  coding (`gzip`) no longer counts as one (`response_signal`: `content_length` is `None`, so the
  size checks of a download skip it), and the size probe of the collections (volume check,
  `DOWNLOAD_SIZE`, `WHOLE_COUNTRY_SIZE`) asks for `Accept-Encoding: identity`
  (`head_signal(identity=True)`). The PGW server gzips its answers for `requests`: the `HEAD`
  said 20 B for the 142 MB archive, so `--whole-country` announced "20 B" and an area request
  no `DOWNLOAD_SIZE`.
- The other size probes ask for the file without a content coding too: the CZ availability
  report (size of the `openzu` files) and the campaign providers of the GUGiK index
  (`record_length`, the volume check of a campaign) use `head_signal(identity=True)`; the
  freshness probes keep the coding of the downloads.

#### Geometry requests by their features (ADR-058)

- A `--geometry` request selects the sheets its features meet, not every sheet of their
  envelopes (seen through Archiwista: downloading for a polygon behaved as if
  it were a rectangle; a diagonal 11 km strip near Kraków took 200 PL-2000 sheets 1:1000 where it
  meets 32). Behaviour change: fewer sheets for non-rectangular areas. `find_sheets_for_geometry`
  (the PL-1992 and PL-2000 sheets of `elevation download`, `imagery download`, `sheet find` and
  of the availability hints) reads each feature whole and keeps a sheet when the feature meets
  its frame in the CRS of the sheet system: a polygon with a positive area (an edge or a corner
  contact does not count), a line along a positive length, a point in its one sheet as before; a
  PL-2000 sheet only by its part inside its zone ([ADR-055](decisions/0055-pl2000-zones-by-powiat.md)). A 300 m wide diagonal strip of 11 km
  takes 37 sheets 1:1000 instead of 216, 6 of 12 at 1:5000 and 8 of 20 PL-1992 sheets. The
  archive sheets (`--format`) and the area of `elevation availability` are the polygons too
  (`read_feature_areas`: convex pieces, holes left out): a triangle over half of a 4 x 4 km square
  measures its 8 km2 and its 5 sheets, not the 16 km2 and 6 sheets of the square. A point or a
  line keeps its envelope there. Unchanged by design (they cut or select by the area envelope):
  `--cutout`, LAZ tiles, the CZ part, and the units of collections, land cover, soils and HSG. A
  feature whose geometry cannot be read is an error (`core.unreadable_feature_geometry`).

#### Nogat standard 1.0 adoption

- A CRS label with surrounding spaces (`" EPSG:5514 "`) no longer fails in the
  pinned transform with PROJ 9.8.

## [0.7.2] - 2026-10-11

### Added

- CLI: `download --product nmpt --bbox/--geometry --target-crs ...`
  — NMPT 1 m cutout from GUGiK WCS (previously
  `Error:`), segment `nmpt/pl_1992_1m_<vcrs>/bbox/`.
- Library: `run_pl_wcs_cutout(cutout, *, provider=None, parent_request=None,
  today=None)` (in `__all__`) — PL cutout from GUGiK WCS: 1 m sheet grid,
  PL land mask from PRG (`A00_Granice_panstwa` minus
  `W02_Morze_terytorialne_RP` and `W03_Morskie_wody_wewnetrzne`, outside the mask
  -9999, 0.0 on land is kept), name `<coords>_<YYYYMMDD>.tif`, sidecar
  `capability="bbox_raster"` with `extra.source` (`composition: "server"`)
  and `extra.mask`. `prepare_pl_cutout(product=)` and
  `download_pl_cutout(product=)`: `"nmt"` or `"nmpt"` (NMPT 1 m cutout,
  segment `nmpt/pl_1992_1m_<vcrs>/bbox/`). `PlCutoutResult.masked_pixels`
  (pixels outside the mask) and `zero_pixels` (0.0 on land; also
  `extra.zero_pixels`, when > 0).
- NMT/NMPT: for a sheet without data in the selected resolution or vertical CRS,
  an `Info:` hint about the variant in which the GUGiK sheet index has that sheet,
  e.g. `Skorowidz GUGiK ma ten arkusz w NMT 1m EVRF2007 — uzyj --resolution 1m`
  (library: `NoCoverageError.hints`, `DownloadResult.no_coverage_hints`).
  Cost: one sheet index query per variant (NMT: 2, NMPT: 1) and
  missing sheet; an error in that query (one attempt) skips the hint,
  and a variant with an error is not queried again until the end of
  the task; the result is unchanged. No-coverage cache entries from
  before 0.7.2 do not have this hint until the end of the TTL (7
  days) — `--force` or `MetadataCache(refresh=True)` refreshes them.
- Library: `DownloadManager(max_year=)` and the public
  `check_year_range(godla)` check the full campaign list before
  the download; `YearRangeError` gives the sheets, available years and hints.
  `available_years(godlo)` of the NMT/NMPT/orthophoto providers returns the ascending years
  from the sheet's full campaign list.
  A campaign sidecar with a range contains `request.max_year`, `request.year`
  for a single year and `extra.available_years`.
- NMT/NMPT/orthophoto: after downloading several flights of a sheet from a year range,
  when the newest is not full, the share of valid pixels is measured
  (`extra.coverage` in the campaign sidecar). The standard-path sidecar
  receives the list `extra.flights` and `extra.better_coverage` (the ID of the flight
  with greater coverage, if one exists); the library returns this ID in
  `SheetFetch.better_coverage` and `DownloadResult.better_coverage`.
  The link still points to the newest flight, not the flight with the greatest coverage.
- LAZ library: `select_tiles(max_year=)`, `discover_tiles(min_year=,
  max_year=)` and `download_laz_area(max_year=)` select tiles from the closed
  range. In an `Error:` about a missing vintage, a year that in the uncovered part
  has only deliveries of incomplete sheets (`czy_ark_wypelniony=NIE`) has
  the note `(tylko arkusze niepelne)`.
  The LAZ sidecar records `request.max_year` (and `request.year`, when the bounds are
  equal), and for known values `extra.acquisition_date` and `extra.full_sheet`.
- CLI `download`: `--max-year YYYY` and `--year YYYY` work for NMT,
  NMPT, orthophoto and LAZ. The year flags only determine the permitted years,
  and `--campaigns` the number of flights per sheet: by default (`newest`) one,
  the newest flight in the range, `--campaigns all` all flights in the range.
  `--year` is a shorthand for both bounds set to the same year; a missing vintage for
  any sheet/tile stops the task before the download, gives the
  available years and a hint. With `--campaigns all`, when an older flight has
  greater measured coverage than the newest, the CLI gives an `Info:` also with `-q`
  (the link stays on the newest flight).
- CLI and library: when at a year bound the link still points to
  a flight outside the task (the link never moves back), the CLI gives
  `Info: N dowiazan wskazuje lokalny lot spoza tego zadania ...` with a line
  `<sheet_code>: sciezka standardowa|full_sheet/ -> dowiazanie <date>_<id>` per
  link; library: `SheetFetch.link_outside_range`,
  `DownloadResult.link_outside_range` (for `full_sheet/`: the fields
  `full_link_outside_range`).
- NMT/NMPT/orthophoto: a second link
  `<segment>/full_sheet/<hierarchy>/<sheet_code>.<ext>` to the newest
  local flight marked in the GUGiK sheet index as full
  (`calyArkuszWypelnionyTrescia = TAK`; full = within the borders of Poland). The same
  mechanism as the standard path: hard link with no space cost (a copy when a
  hard link is unavailable), never backwards, sidecar with `extra.link_target`. When the
  newest flight is full, both links point to the same file.
  `FileStorage.list_files()` skips `full_sheet/`, `FileStorage.delete()`
  removes both links (files in `kampanie/` remain); new
  `FileStorage.get_full_sheet_path()`. Library: `SheetFetch.full_link`,
  `SheetFetch.full_link_outside_range`, `DownloadResult.full_links`,
  `DownloadResult.full_link_outside_range`.
- Library: `DownloadManager(full_sheet=True)` (property
  `full_sheet`) — when the newest flight of a sheet in the year range is not
  full, it additionally downloads the newest full flight from that range
  (at most one additional flight per sheet) and links it in `full_sheet/`;
  the standard path still points to the newest flight. The campaign sidecar of such a
  task has `request.full_sheet: true`. Sheets without a full flight
  in the sheet index: `DownloadResult.without_full`. A provider without campaigns
  with `full_sheet=True` = `ValidationError`.
- CLI `download --full-sheet` (NMT/NMPT/orthophoto PL, also with year flags):
  when the newest flight of a sheet is not full, it additionally downloads the newest
  full flight from the range and links it in `<segment>/full_sheet/`. The summary
  counts campaign files (`Downloaded 2 campaign files for 1 sheets ...`).
  `--full-sheet` with `--product laz` or `--target-crs` = `Error:` before
  the network (code 1); for CZ like other campaign options (`Error:` without PL, `Info:`
  for PL+CZ under `--country auto`). With `--campaigns all` it has no effect.
- `--geometry` with a GPKG file with multiple layers without `--layer` (`download`,
  `landcover download`, `soilgrids hsg`): one `Info:` on stderr (also
  with `-q`) with the name of the first layer used, the list of the others and the hint
  `--layer`. The layer selection is unchanged.
- `--country auto` for a PL+CZ area without `--vertical-crs`: one `Info:` before
  the download, that the PL part is in EVRF2007 and the CZ part in Bpv (difference approx.
  0.11-0.15 m), with the hint `--vertical-crs EVRF2007` (one CRS for
  both). Default CRSs are unchanged. Country envelopes are rectangular, so the
  notice also appears for tasks in which the CZ part turns out to be empty.

### Changed

- CLI `download --bbox/--geometry --target-crs` (PL): cutout from GUGiK WCS
  instead of a sheet mosaic ([ADR-035](DECISIONS.md#adr-035-pl-cutouts-from-gugik-wcs-with-a-prg-land-mask)) — 1 m sheet grid, server flight composition,
  nodata -9999 outside PL land (PRG mask), name `<coords>_<YYYYMMDD>.tif`, every
  run downloads (no `Skipped`; `--force`, `--workers` and `--scale` have no
  effect). `--resolution 5m --target-crs` = `Error:` (code 1, before the network).
  Instead of the sheet list and notices about sheets (`Warning:` R5/E13/I-1,
  `Info:` W1) there is an `Info:` about the number of WCS queries (when > 1 or
  the result >= 1 GiB) and a `Warning:` when the area lies entirely outside PL
  land. Year flags, `--campaigns all` and `--full-sheet` with `--target-crs`
  remain `Error:` (new content). What to do: for a 5 m cutout or the newest
  sheet flight ([ADR-028](DECISIONS.md#adr-028-choosing-the-gugik-sheet-index-record-and-extrasource)) — download sheets without `--target-crs` (or the
  sheet API); scripts looking for a file by name without a date — match the
  pattern `<coords>_*.tif`; older cutouts without a date are left untouched.
- `download_pl_cutout()` downloads the cutout from GUGiK WCS (`run_pl_wcs_cutout`):
  1 m sheet grid, server flight composition (not the newest flight of [ADR-028](DECISIONS.md#adr-028-choosing-the-gugik-sheet-index-record-and-extrasource)),
  nodata -9999 outside PL land (PRG mask), name with the download date
  `<coords>_<YYYYMMDD>.tif`, every call downloads (no `skipped`),
  `resolution="5m"` = `ValidationError`. The sheet parameters `geometry`,
  `layer`, `scale`, `max_workers`, `force`, `on_progress`, `cache` have no
  effect; a non-default value gives a `DeprecationWarning` (removal
  in 0.8.0). The sheet API (`prepare_pl_cutout` -> `select_pl_cutout_sheets`
  -> `run_pl_cutout`, `build_cutout_from_sheets`) works unchanged and is
  deprecated (removal in 0.8.0); `run_pl_cutout` with
  `cutout.product="nmpt"` = `ValidationError`. What to do: for a cutout from sheets
  (newest flight ADR-028, 5 m) — `prepare_pl_cutout` ->
  `select_pl_cutout_sheets` -> `run_pl_cutout`; do not pass the sheet
  parameters of `download_pl_cutout`; code looking for a file by name without a date —
  use `PlCutoutResult.path`.
- The `Warning:` about an incomplete newest campaign (E13) splits sheets: "pelny
  lot w <segment>/full_sheet/", "brak pelnego lotu w skorowidzu" (with year
  flags: "... w zakresie lat zadania") and "pelny lot nie pobrany ... — uzyj
  --full-sheet". Notices about campaign options
  for CZ mention `--full-sheet`. Scripts matching the old text
  need to be fixed.
- The CLI notice about sheets without GUGiK data does not guess the cause
  "(morze, obszar za granica)": it says that the GUGiK sheet index does not have these
  sheets for the selected product and resolution, and gives the sea, borders and lack of
  NMT 5 m in part of the country as examples (checked live: e.g.
  `N-34-130-D-d --resolution 5m` — 6 of 16 sheets without 5 m, NMT 1 m exists).
  Scripts matching the old text need to be fixed.
- `--year` with `--product nmt|nmpt|orto` is no longer ignored: it downloads the
  given vintage or returns an `Error:` with the list of years. What to do: remove
  `--year` passed only "just in case" or choose an appropriate
  `--min-year`/`--max-year` range.
- `--year`/`--max-year` with `--target-crs` return an `Error:` (like `--min-year`
  before). What to do: do not pass year flags for a cutout (a cutout
  from WCS has the server flight composition, without year selection).
- `--campaigns all --min-year` always queries all layers of the sheet index,
  to be able to give the full list of vintages. `campaigns_cache` entries from a partial
  scan are queried again. What to do: nothing (the cost is 1-3 additional GetFeatureInfo
  queries per sheet once every 7 days).
- `DownloadManager(min_year=...)`: a sheet with data only outside the range
  stops the whole task (also the list/hierarchy) before the download, instead of
  being skipped. A failure of the sheet index check also stops the task;
  the local fallback without verification still works without year bounds.
  What to do: for lists with a deliberate omission of older sheets, download without
  the bound and filter by `extra.campaign.date`, or lower the bound.
- `validate_campaign_args(campaigns, min_year, max_year)` has a new
  mandatory argument (internal function, outside `__all__`). What to do: code
  calling it directly adds `max_year`.
- LAZ `--year`/`--min-year`: parts of the area available only in other
  vintages were downloaded partially without a notice; now the task
  stops before the download, gives the tile vintages and a hint.
  WFS queries all vintages of the service also with `--year`. What to do:
  if you deliberately want to download less data, apply the hint
  `--min-year`/`--max-year` or narrow `--bbox`.
- `mosaic_and_crop()` without `dtype=` for sources with different band types
  (e.g. ASC int32 alongside float32) ends with a `ValidationError` with a list of types;
  previously the result got the type of the first source (e.g. float heights truncated
  to integers without a trace). What to do: for mixed sources
  pass `dtype=` (e.g. `"float32"`).
- `download_bbox()` NMT 1 m KRON86 (GeoTIFF; also
  `DownloadManager.download_bbox`): the file extent is the bbox expanded
  outwards to the source grid (pixel edges `k + 0.5` m, < 1 px on each
  side), and an area above 16 Mpx is downloaded in pieces and stitched without
  resampling ([ADR-034](DECISIONS.md#adr-034-common-mechanism-for-area-queries-chunks-on-the-source-grid)). Sidecar `request.bbox` = the task bbox. What to
  do: nothing; whoever relied on an extent equal to the bbox reads the extent from the file.
  Orthophoto and PNG/JPEG — one query as before (NMPT: below).
- `download_bbox()` NMT 1 m EVRF2007 works (previously `ValidationError`
  about a withdrawn endpoint): float32 heights from WCS `DigitalTerrainModel`
  (`image/x-aaigrid`, saved as GeoTIFF EPSG:2180) on the 1 m
  sheet grid; `is_wcs_available()` EVRF2007 = `True`, the WCS channel `pl.gugik.nmt_1m`
  in the registry has both vertical CRSs. What to do: nothing; whoever caught
  `ValidationError` for EVRF2007 can remove the workaround.
- `download_bbox()` NMPT: resolution 1 m (`SCALEFACTOR=0.5`; previously
  0.5 m) on the 1 m sheet grid, in pieces like NMT; the registry `pl.gugik.nmpt`
  has the WCS channel `bbox_raster`. What to do: nothing; the result matches NMPT 1 m
  sheets (over a 0.5 m flight — a 0.5 m pixel centred on a whole metre).
- `download_bbox()` NMT EVRF2007 and NMPT download `image/x-aaigrid` pieces
  (NMT up to 1 Mpx; NMPT up to 4 Mpx of 0.5 m coverage pixels = 1 Mpx of a 1 m result —
  host hangs hit pieces of every size, so fewer pieces
  means fewer retries; measured:
  ASC approx. 20 s/Mpx and approx. 20 MB/Mpx; a longer task is silent before the first
  byte for longer than the 30 s read timeout). KRON86 NMT unchanged (GeoTIFF,
  16 Mpx). Every WCS query with a grid (NMT, NMPT, also KRON86) has an
  even width and height: the grid-aligned extent is
  widened by at most 1 px to the east/south and clipped after stitching
  (with an odd size the server takes the middle row and column
  from the neighbouring source pixel when it resamples — NMPT `SCALEFACTOR`,
  NMT 1 m over a 0.5 m flight; live measurement 2026-10-11). An
  `image/x-aaigrid` piece waits for the first byte for at least 120 s
  (`WCS_ASC_READ_TIMEOUT`; the caller's `timeout`, when larger): the server does not
  send anything before computing the whole piece (NMPT: 19-106 s live).
  What to do: nothing; large EVRF2007/NMPT areas take
  correspondingly longer than KRON86.
- Library: geometry functions (`get_overall_bbox`, `read_feature_bboxes`,
  `find_sheets_for_geometry`, `read_source_crs`) for a GPKG with multiple
  layers without `layer=` log the choice of the first layer as a `WARNING`
  (previously `INFO`, invisible by default). What to do: pass `layer=` if the
  message is a nuisance.

### Fixed

- The BDOT10k county query (WFS PRG) expands the area outwards
  with millimetre accuracy; previously rounding to whole metres
  could miss a county touching the area within a strip of up to 0.5 m,
  and `teryt_for_point` queried once for the point itself and once for a 2 m square.
- WFS PRG: a response in which `numberReturned` differs from the number of
  county codes read ends with `DownloadError` instead of a silently
  shorter list of counties (and a missing BDOT10k package).
- BDOT10k: the `timeout` option (`Bdot10kProvider.download_by_bbox/godlo`,
  `LandCoverManager.download_by_bbox/godlo/download_all_counties`)
  now also applies to the county query in WFS PRG; previously that query
  always used 30 s. Without `timeout`, the manager keeps 30 s.
- Sheet codes with non-ASCII digits (e.g. full-width `M-３３-８-A`,
  `6.１４５.２０`, CZ `７３０_５５５５`) are rejected (`ParseError`);
  previously PL-1992 and PL-2000 passed validation and ended up in paths
  and sidecars in a form different from the GUGiK sheet code. What to do: give the sheet code
  using the digits `0-9`.
- BDOT10k `keep_raw=True`: a failed write of the original ZIP on re-download
  leaves the previous GPKG and its sidecar unchanged (the merged GPKG
  replaces the previous one only after the ZIP is written). Previously the previous GPKG
  was overwritten and then deleted, leaving a sidecar without a data file.
- `download_bbox()` for NMT/NMPT/orthophoto no longer saves a WCS error report
  (`ows:ExceptionReport`, XML with HTTP 200) as a raster file — it is a
  `DownloadError`. NMT 1 m with a bbox outside the source grid gave content
  shifted by a fraction of a pixel relative to the georeferencing (the server resamples to
  the task grid); now the task is aligned to the source grid.
- `download_bbox()` NMPT returned a 3-band RGB uint8 (colour preview)
  instead of heights; now 1 float32 band with heights (1 m on the sheet
  grid, bit for bit with the NMPT 1 m sheets). The WCS NMT EVRF2007 entry
  pointed to a non-existent endpoint (`DigitalTerrainModelFormatTIFFEVRF2007`,
  HTTP 404) — replaced with the working `DigitalTerrainModel`.

## [0.7.1] - 2026-10-09

### Added

- Roadmap to v1.0.0 in the documentation ([`docs/SCOPE.md` 3.3](SCOPE.md#33-roadmap-to-v100), [`docs/PRD.md`](PRD.md)
  section 8): the complete set of public GUGiK data, ready-made data for each
  product, a data manager (versioned store, project manifest),
  a QGIS plugin and a web GUI.
- Stable public API: `get_with_retry`, `make_gugik_session`,
  `mosaic_and_crop`, `check_source_grid` exported from `kartograf`.
- `MetadataCache(strict=True)`: an SQLite error ends with `CacheError`
  (a new exception) instead of silently disabling the cache.
- Sidecar: `sha256` and `size_bytes` of the data file at the top level
  (all products). NMT/NMPT/orthophoto sheet sidecar: in `extra.source`
  `height_rmse_m`, `position_rmse_m`, `archive_module`,
  `declared_vertical_crs` from the sheet index record. Cache entries of records
  from before 0.7.1 are queried again.
- Verification of GUGiK sheets (B4): the sheet index record URL must contain
  the sheet code (NMT, NMPT, orthophoto), and the extent from the ASC header (NMT/NMPT) must lie
  within the sheet code frame (at least 50 % of the file area, frame in the file's CRS —
  PL-2000 sheets published in EPSG:2180 pass);
  a mismatch = sheet `DownloadError`, the file is not saved.
- `discover_teryts_for_bbox(bbox, *, session, cache)` and
  `teryt_for_point(x, y, crs, ...)`: TERYT county codes from the GUGiK WFS PRG
  (geometry filter); a service error or a list truncated by paging =
  `DownloadError`, an empty list only for a valid response without
  features. Responses go to the metadata cache (new table
  `teryt_bbox_cache`; `cache stats`: `TERYT entries` counts points and
  areas).
- BDOT10k from multiple counties: `LandCoverManager.download_all_counties(bbox=
  | godlo=, layers=)` downloads the package of EVERY county intersecting the area
  (TERYT from WFS PRG), optionally only selected layers (e.g. `PTWP`,
  `SWRS`); `Bdot10kProvider.download_package` returns `Bdot10kPackage`
  (`path`, `teryt`, `url`, `format`; exported from `kartograf`).
  `LandCoverManager(cache=)` passes the metadata cache to providers
  created by name (BDOT10k, SoilGrids).
- BDOT10k sidecar: `extra.source` (`url`, `teryt`, `format`) and `extra.http`
  (`etag`, `last_modified`, `content_length` from the response; the GUGiK package
  server currently provides only `Content-Length`). `keep_raw=True` keeps the
  original GUGiK ZIP next to the GPKG (full package: `bdot10k_teryt_<TERYT>_GPKG.zip`
  without a layer token, the same file regardless of the `layers=` filter, with its own
  sidecar; GPKG only). `Bdot10kPackage` has the fields `http` and `raw_path`.
- CZ cutout in the library: `download_cz_cutout(bbox, output_dir=,
  target_crs=, vertical_crs=, resolution=)` (e.g. EPSG:2180 + EVRF2007;
  grid from the requested area, as in the CLI) and `run_cz_cutout` with its own
  provider; the result `CzCutoutResult` with the flag `all_nodata` (also
  in the sidecar and in the log), the sidecar is written by the library. Splitting the area by
  country: `countries_for_bbox`, `split_bbox_by_country`. The CLI (`--bbox`/
  `--geometry` for CZ) uses the same implementation — messages
  and exit codes unchanged, the CZ cutout sidecar gets
  `extra.all_nodata` (`true`/`false`).
- `build_cutout_from_sheets(sheet_paths, bbox, target_crs, output_path, *,
  resolution, vertical_crs)`: an NMT PL cutout from local sheets without
  network requests, the result and sidecar under the path given by the
  caller (grid rules as in `download_pl_cutout`). A missing or
  unreadable sheet and an `output_path` equal to an input sheet =
  `ValidationError` before writing.
- `hsg_from_rasters(clay, sand, silt, *, bbox, crs, pixel_m, output_path)`:
  HSG from ready-made SoilGrids rasters (g/kg) on an explicitly given grid, without
  default values (input nodata only from the tag, as in
  `calculate_hsg_by_bbox`); a sidecar with the `sha256` of the input layers
  (`extra.source_files`: `name`, `file`, `sha256`; `extra.source_layers`
  as in `calculate_hsg_by_bbox` — a list of the names `clay`, `sand`, `silt`).
- Verification of the vertical CRS of the GUGiK sheet index record (NMT/NMPT): the field
  `ukladWspolrzednychPionowych` must match the requested CRS
  (`PL-KRON86-NH` for KRON86, `PL-EVRF2007-NH` for EVRF2007); any other value
  = campaign `DownloadError` before the file is downloaded (`newest` and `all`, also
  `GugikProvider.download`). A record without this field is accepted.
  New: `kartograf.download.campaigns.verify_record_vertical_crs`,
  `RECORD_VERTICAL_CRS`, `kartograf.providers.pl.require_nmt_vertical_crs`
  (`nmt_vertical_crs` unchanged).

### Changed

- `DownloadManager.download_sheet()` sets `last_result` also for a
  single sheet (a one-element `DownloadResult`); previously `None`.
  What to do: code that treated `last_result` after `download_sheet()`
  as `None` can now read the sheet result from it.
- Documented: with campaigns (`campaigns=`) the source of a sheet's origin
  is the sidecar, not `source_info()` (A12).
- PL-1992 sheet codes outside the nomenclature range (a zone other than M/N, a column outside
  33-35, a 1:200 000 sheet outside 1-144, e.g. `N-34-999-D`) end with
  `ParseError` before any network request; previously they reached
  services with a bbox of `inf` or outside Poland. What to do: nothing if the sheet codes
  are correct; code that expected `DownloadError` or an empty result for such sheet codes
  should catch `ParseError` (or `ValidationError`).
- `ParseError` inherits from `ValidationError` — `except ValidationError`
  also catches sheet code errors. What to do: if the code handles both exceptions separately,
  `except ParseError` must come before `except ValidationError`.
- Numbers in a PL-1992 sheet code are written without leading zeros, as in the GUGiK
  sheet index (`M-33-036-A` -> `M-33-36-A`) — in the path, sidecar and result,
  also in land cover file names (`..._godlo_M-33-36-A`) and in the default
  result name of `kartograf soilgrids hsg --godlo`
  (`hsg_M-33-36-A_<depth>.tif`). Files saved earlier under a sheet code
  with leading zeros are not recognised; download them again.
- `find_sheets_for_bbox` returns only sheet codes within the PL-1992 nomenclature range:
  an area extending beyond the M/N zones and columns 33-35 (e.g. a bbox across 12E)
  yields sheet codes only for its Polish part, an area entirely outside the range —
  an empty list (previously also sheet codes outside the range, which have no data).
  What to do: nothing — the removed sheet codes had no data anyway; code that
  treated an empty list as an error now gets it for an area entirely
  outside Poland.
- `kartograf landcover download --source bdot10k` with `--bbox`, `--godlo`
  or `--geometry` downloads all counties in the area (previously one, from the
  centre of the area — the rest of the area silently without data) and prints
  a `Downloaded to:` line for each file.
- The BDOT10k file is always named `bdot10k_teryt_<TERYT>.gpkg` (`.zip` for
  SHP), also with `--bbox`/`--godlo`/`--geometry` — it contains the whole county
  package. The previous `bdot10k_bbox_*`/`bdot10k_godlo_*` are not
  recognised; download the area again. A file with a layer filter carries their
  codes in the name (`bdot10k_PTWP-SWRS_teryt_<TERYT>.gpkg`).
- `LandCoverManager.download_by_bbox`/`download_by_godlo` for BDOT10k: an area
  from several counties ends with `ValidationError` with a list of codes (use
  `download_all_counties`), an area without a county — `NoCoverageError`; the sidecar
  of a single-county file has `extra.parent_request` (the task area).
- `Bdot10kProvider.download_by_bbox` (and `LandCoverManager` for BDOT10k)
  accepts an area in any supported CRS — previously a CRS other than
  EPSG:2180 ended with `ValueError`; the area is converted to EPSG:2180
  for the PRG query. The private `Bdot10kProvider._get_teryt_for_point`
  (WMS GetFeatureInfo) and `WMS_ENDPOINT` are removed without replacement — use
  `teryt_for_point`/`discover_teryts_for_bbox`.
- Library: `create_nmt_provider`, `DownloadManager` (without a provider or
  with a provider without its own `vertical_crs`) and `download_pl_cutout` with
  `resolution="5m"` and `vertical_crs="KRON86"` end with `ValidationError`
  (NMT 5 m exists only in EVRF2007); previously they silently switched the CRS to
  EVRF2007 with a warning in the log. What to do: give `vertical_crs="EVRF2007"`
  (or `resolution="1m"` when KRON86 is needed). CLI — see the entry
  below (also an error).
- CLI: `kartograf download ... --resolution 5m --vertical-crs KRON86`
  (NMT PL: sheet code, hierarchy, `--bbox`/`--geometry`, cutout `--target-crs`,
  also `--country auto`) ends with `Error: NMT 5m (PL) jest dostepny tylko
  w EVRF2007 ...` and exit code 1 before anything goes to the network; previously the CLI
  switched the CRS to EVRF2007 with an `Info:` message and downloaded (code 0).
  `--resolution 5m` without `--vertical-crs` works as before (EVRF2007). What to
  do: omit `--vertical-crs` or give `--vertical-crs EVRF2007`;
  for KRON86 use `--resolution 1m`.
- Downloading GUGiK NMT/NMPT/orthophoto sheets (CLI and `DownloadManager`, also
  cutout `--target-crs`) rejects records and files that passed in 0.7.0:
  a record URL without the sheet code, an ASC file outside the sheet code frame (B4) and an NMT/NMPT record
  declaring a vertical CRS other than the requested one — sheet (campaign)
  `DownloadError`, the file is not saved. The record checks run before
  skipping an already downloaded campaign, and `--force` (`skip_existing=False`) does not
  disable them. What to do: check the record in the GUGiK sheet index (geoportal) —
  the message gives the sheet code and the mismatch; this is a data error at the source that
  is worth reporting to GUGiK; for other sheets the download continues (list:
  sheet failure according to R5, `--campaigns all`: the remaining campaigns).
- The message `Error: --campaigns all nie dziala z --target-crs` no longer
  refers to "narzedzia 0.7.1" (campaign composition has no assigned release,
  [ADR-030](DECISIONS.md#adr-030-campaign-strategies-newestall---min-year-and-the-kampanie-layout-with-a-hard-link) erratum 6); exit code unchanged.
- `kartograf download --year RRRR` and `--min-density N` with `--product`
  nmt/nmpt/orto end with `Error:` and exit code 1 before the network (previously the options were
  silently ignored: code 0 and the newest data). Applies to all paths
  (sheet code, hierarchy, sheet list, `--bbox`, `--geometry`, `--target-crs`,
  `--country auto`, CZ); `--product laz` unchanged. Year selection for
  NMT/NMPT/orthophoto will arrive in 0.7.2. What to do: omit the option or — for the year —
  use `--min-year RRRR` (the newest campaign not older than the given year;
  PL only, without `--target-crs`; for CZ-only tasks — CUZK has no year
  selection, the message says to omit `--year`); scripts passing `--year`/
  `--min-density` to products other than LAZ must remove them.

### Fixed

- Merging a BDOT10k package no longer silently skips a table with a repeated
  name — it is a `DownloadError`.
- BDOT10k: package layers are extracted in a streaming manner (without loading
  the whole layer into memory), and `keep_raw` saves the ZIP without a second copy
  in memory. An I/O error during extraction, merging or ZIP writing
  (no space, out of memory) is a `DownloadError` (CLI: `Error:` with a description,
  exit code 1), not a bare `OSError`. A failed write of the original ZIP now removes the
  already saved GPKG — no data file is left without a sidecar.
- `cache stats`: `TERYT entries` counts PRG responses from `landcover download`
  (U5).

## [0.7.0] - 2026-10-08

Multi-country release. Main novelties relative to 0.6.1:

- **Czechia (CUZK, stage 1):** NMT DMR 5G (2 m, TM33 tiles) and DMR 4G (5 m,
  SM5 sheets) by sheet code or `--bbox`/`--geometry`; `--country
  {pl,cz,auto}` (default `auto`) splits a border area into separate
  files per country with a shared `extra.parent_request`.
- **New LAZ product:** LIDAR point clouds (ALS) from GUGiK via WFS
  (`--product laz`), the newest tile per area by default ([ADR-029](DECISIONS.md#adr-029-choosing-laz-tiles-by-area-coverage-and-downloading-laz-in-the-library)).
- **PL cutout `--target-crs`:** one merged NMT GeoTIFF for a bbox or
  geometry in EPSG:2180/5514/3045, local reprojection with a pinned operation
  ([ADR-027](DECISIONS.md#adr-027---target-crs-for-pl--merged-bbox-cutout-mosaic--pinned-warp)); `download_pl_cutout` in the library.
- **GUGiK campaigns:** `--campaigns {newest,all}` and `--min-year`; files
  in `<segment>/kampanie/`, the standard path is a hard link to the
  newest campaign ([ADR-030](DECISIONS.md#adr-030-campaign-strategies-newestall---min-year-and-the-kampanie-layout-with-a-hard-link)).
- **New `data/` layout and `.meta.json` sidecar:** segments
  `<product>/<country>_<crs>[_<variant>][_<vcrs>]` ([ADR-026](DECISIONS.md#adr-026-data-layout-per-product--segments-and-templates-in-descriptors)), next to each
  downloaded file CRS/licence/nodata/task metadata (keys per [ADR-031](DECISIONS.md#adr-031-identifier-language--english-sidecar-from-070-apicli-until-v100)).
- **Reliability:** a single HTTP transport (retries only for network/429/5xx),
  GUGiK sheet index layers solely from GetCapabilities, explicit
  `NoCoverageError` instead of silent substitutes, a metadata cache resistant
  to corruption.

### Breaking changes

#### `data/` layout and output files
- **New `data/` layout** ([ADR-026](DECISIONS.md#adr-026-data-layout-per-product--segments-and-templates-in-descriptors)): segments
  `<product>/<country>_<crs>[_<variant>][_<vcrs>]` explicitly encode the country, the horizontal
  CRS (PL: 1992/2000 — closing the deferred [ADR-017](DECISIONS.md#adr-017-pl-2000-sheet-naming--composition-pattern-with-auto-detection)) and the vertical one
  (kron86/evrf2007/bpv; orthophoto without a vertical one), e.g. `nmt/pl_1992_1m_evrf2007/`,
  `orto/pl_1992/`. `<crs>` follows from the sheet code format of EACH file separately
  (dots -> `2000`, hyphens -> `1992`; LAZ tiles — the tile's `uklad_xy`).
  Kartograf does not migrate `data/` automatically (table in "Migrating
  from 0.6.1"). The `landcover/` directory is unchanged (CORINE/SoilGrids file names
  — below). Canonical description: [`docs/ARCHITECTURE.md`](ARCHITECTURE.md)
  section 3.
- **Campaigns ([ADR-030](DECISIONS.md#adr-030-campaign-strategies-newestall---min-year-and-the-kampanie-layout-with-a-hard-link)):** the real PL NMT/NMPT/orthophoto files reside solely
  in `<segment>/kampanie/<date>_<id>/<sheet code hierarchy>/<sheet code>.<ext>`;
  the standard path `<segment>/<hierarchy>/<sheet code>.<ext>` is
  a hard link (or a copy) to the newest local campaign
  (details in Added, "GUGiK campaigns"). A regular file at the standard
  path (e.g. moved over from 0.6.1) is unknown to Kartograf:
  the first run downloads it again into `kampanie/` and replaces it with
  a link. Copy `data/` only preserving hard links
  (`rsync -aH`/`cp -a`), otherwise a duplicate appears.
- **The default `newest` queries the sheet index on every run** when the
  record cache (7 days) has expired, and downloads the newer campaign if one has appeared;
  a re-run "without network" works only within the cache window.
- `FileStorage.list_files()` returns standard paths by default — without
  `kampanie/` and without dangling links (`list_files(campaigns=True)` = only
  `kampanie/`).
- **BDOT10k `--format SHP` / `format="SHP"`** writes a ZIP archive
  with shapefiles under the `.zip` extension (e.g. `bdot10k_teryt_1465.zip`,
  sidecar next to it) and returns that path (also via bbox/sheet code); in 0.6.1 the ZIP
  went to the given path, usually `.gpkg`, which pretended to be a GeoPackage.
  The CLI prints the actual path (review N1).
- **`LandCoverManager.download_by_teryt/download_by_bbox/download_by_godlo`
  without `output_path` name files the same way as `download()`** — it was
  `CORINE Land Cover_N-34-130-D.gpkg` (spaces, source label), it is
  `corine_2018_godlo_N-34-130-D.<ext>` (pattern below); the extension is set by the
  provider (CORINE `.tif`/`.png`, SoilGrids `.tif`). Scripts that build the
  result path from the source name need fixing (A5-2, N14).
- **`soilgrids hsg` names the default file with the depth:**
  `hsg_<sheet_code>_<depth>.tif` (e.g. `hsg_N-34-130-D_0-5cm.tif`) and
  `hsg_bbox_<depth>.tif`; it was `hsg_<sheet_code>.tif` / `hsg_bbox.tif`, so
  successive `--depth` values silently overwrote the result. The HSG sidecar with `--godlo`
  / `calculate_hsg_by_godlo` also writes `request.sheet` (next to the
  derived `bbox`/`bbox_crs`); `--bbox`/`--geometry` without `sheet`.
  Scripts that build the HSG result path need fixing. The statistic
  (`stat`) is not a CLI parameter (always `mean`); in the library the file name
  is chosen by the caller (`output_path`).
- **Land cover file names carry content parameters** (U3, silent data
  loss in 0.6.1): `soilgrids ... --property clay`, followed by `--property
  sand` for the same area wrote the same file
  `soilgrids_bbox_<coords>.tif` — the second result silently overwrote the first;
  the same for CORINE with a different `--year`. New pattern
  `<source>[_<parameter>...]_<mode>_<id>.<ext>`, `<source>` = the value of
  `--source` (`bdot10k`/`corine`/`soilgrids`), parameters including default
  values:
  `soilgrids_<property>_<depth>_<stat>_bbox_<coords>.tif` (e.g.
  `soilgrids_clay_0-5cm_mean_bbox_770000_509000_772000_511000.tif`),
  `corine_<year>_godlo_N-34-130-D.tif` (`.png` from the WMS preview); it was
  `soilgrids_bbox_<coords>.tif` and `corine_land_cover_bbox_<coords>.<ext>`.
  BDOT10k unchanged (`bdot10k_teryt_1465.gpkg`/`.zip` — the format is distinguished by
  the extension). The same parameters = the same path (a repeated download
  overwrites as before). The sidecar records the parameters in `request`
  (`property`/`depth`/`stat`, `year`, `format`), and the GeoTIFF result's `nodata` is
  read from the file (`null` when the file does not declare it). Files from 0.6.1
  (old names) are not recognised — Kartograf neither changes nor
  reads them.
- **`DownloadManager` takes the segment from the provider:** without an explicit `storage=`
  the subdirectory comes from the provider descriptor (it was: always the NMT 1m segment,
  so `DownloadManager(provider=GugikNmptProvider())` wrote to the NMT directory
  and with `--force` overwrote its files; now `nmpt/pl_<crs>_1m_<vcrs>/`,
  A2-2), and the vertical CRS of the segment comes from the PROVIDER, not from the manager flag
  `vertical_crs=` (`DownloadManager(provider=GugikProvider(vertical_crs=
  "KRON86"))` wrote to `nmt/pl_1992_1m_evrf2007/` next to a sidecar with
  `EPSG:9650`; applies to the library, not the CLI).
- **Output directories are created only on write:** `LandCoverManager()`
  does not create `output_dir` (default `./data/landcover`) in the constructor,
  and `MetadataCache()` does not create the `.kartograf_cache.db` file on
  construction (details in Changed). Code that assumes `output_dir` exists
  right after `LandCoverManager(...)` must create it itself.

#### Sidecar `.meta.json`
- **The sidecar is new in 0.7.0** (next to each downloaded file, schema
  `kartograf-meta/1`, description in Added). The keys are English ([ADR-031](DECISIONS.md#adr-031-identifier-language--english-sidecar-from-070-apicli-until-v100)) —
  consumers reading sidecars from the 0.7.0-dev development versions must
  switch to the new names; the schema stays `kartograf-meta/1` (unreleased before 0.7.0),
  with no compatibility layer:

  | Was (0.7.0-dev) | Is |
  |---|---|
  | `request.godlo` (all tracks) | `request.sheet` |
  | `extra.source.godlo` | `extra.source.sheet` |
  | `extra.source.aktualnosc` / `aktualnosc_rok` | `extra.source.acquisition_date` / `acquisition_year` |
  | `extra.source.uklad` | `extra.source.declared_crs` |
  | `extra.source.zrodlo_danych` | `extra.source.data_source` |
  | `extra.source.numer_zgloszenia`, `extra.campaign.zgloszenie` | `survey_work_id` (in both) |
  | `extra.source.skorowidz` | `extra.source.index_url` |
  | `extra.source.dt_pzgik`, `extra.campaign.dt_pzgik` | `pzgik_date` (in both) |
  | `extra.source.kolor` (orthophoto) | `extra.source.color` |
  | `extra.godlo_kafla` / `rok` / `gestosc` (LAZ) | `extra.tile_sheet` / `year` / `nominal_density` |
  | `extra.uwaga` (CORINE PNG) | `extra.note` |
  | `extra.podil` (CZ SM5) | `extra.cz_share` |
  | `extra.sheet_sources[]`: `godlo`, `aktualnosc` | `sheet`, `acquisition_date` |

  `teryt` stays (the register's proper name). Canonical table:
  [`docs/ARCHITECTURE.md` 3.2](ARCHITECTURE.md#32-sidecar-schema-kartograf-meta1). Consequences for old local data —
  "Migrating from 0.6.1", data from 0.7.0-dev.

#### Library API
- **Deep provider import paths changed without shims**
  (`from kartograf.providers.bdot10k import Bdot10kProvider` ends in
  `ModuleNotFoundError`); the public `from kartograf import ...` UNCHANGED.
  Table in "Migrating from 0.6.1".
- **The `LandCoverProvider.download_by_teryt` wrapper narrows its positional arity**:
  positionally it accepts only `teryt`, `output_path`, `timeout`; a further
  positional argument (e.g. `format` in `Bdot10kProvider.download_by_admin_unit`
  as the 4th argument) ends in `TypeError` — pass it as a keyword
  (`format=...`).
- **`SoilGridsProvider.download_by_teryt()` raises `NotImplementedError`** —
  until now it returned, as a success, data for a fixed 60x60 km area around the centre of the
  VOIVODESHIP (2-digit TERYT prefix), identical for every municipality (Polish gmina).
  Use `download_by_bbox()` or `download_by_godlo()` (A4-3).
- **`GugikProvider.download_bbox(vertical_crs="EVRF2007")` ends in
  `ValidationError`** with a remedy, before going out to the network — GUGiK withdrew the
  WCS endpoint `DigitalTerrainModelFormatTIFFEVRF2007` (404 also for
  GetCapabilities), so WCS NMT 1m works only in KRON86; the WCS channel of the
  `pl.gugik.nmt_1m` descriptor declares only `EPSG:9650` (WCS NMPT is
  not affected). EVRF2007 heights from a bbox: `--bbox` (OpenData sheets)
  or the `--target-crs` cutout/`download_pl_cutout` (A1-4).
- **`find_sheets_for_bbox()`/`find_sheets_for_geometry()`: touching
  edges are not an intersection** — a positive intersection area counts, so
  a bbox equal to a sheet in its CRS (EPSG:4326 for PL-1992, zone
  2176-2179 for PL-2000) returns ONLY its sheets (a bbox in EPSG:2180
  passes through a wider WGS84 envelope and also returns neighbours — e.g.
  9 sheet codes for `N-34-130-D-d-2-4`). The same on a grid line and on the border of
  PL-2000 zones (A1-7, A9-1):

  | query | was | is |
  |---|---|---|
  | bbox of sheet `N-34-130-D`, `--scale 1:50000` | 9 sheet codes | 4 (`N-34-130-D-a..d`) |
  | bbox of sheet `N-34-130-D-d-2-4` (1:10000) | 4 sheet codes | 1 |
  | bbox of sheet `6.179.12.20` (PL-2000, `--scale 1:2000`) | 9 sheet codes | 1 |
  | point / degenerate bbox (<= ~2e-9 units) | `[]` (PL-1992) / 4 sheet codes (PL-2000) | 1 sheet (the one to the E/N of the grid line) |

- **`find_sheets_for_bbox`/`find_sheets_2000_for_bbox`: input validation**
  — an unknown `system=` value ends in `ValidationError` instead of a silent
  fallback to PL-1992; an inverted bbox (`min > max`) or one with NaN/inf —
  `ValidationError` (until now a garbage sheet, e.g. `BBox(10, 10, 5, 5)` ->
  `L-33-1-D-c-4-3`, or `ValueError`). A point bbox is still allowed.
- **`get_parent()`/`get_children()`/`get_all_descendants()` and `parse
  --hierarchy` for 1:1000000 <-> 1:500000: correct quadrant geometry** —
  the quadrant is computed from the position of the 1:200000 sheet in the 12x12 grid (6x6 blocks:
  A = NW, B = NE, C = SW, D = SE), rather than from bands of 36 consecutive numbers.
  72 of the 144 1:200000 sheets get a different parent than in 0.6.x,
  and `get_all_descendants()` of a 1:500000 sheet returns the proper quadrant
  instead of a horizontal band (A1-1).
- **Removed public attributes and methods of the classes exported in `kartograf`**
  (access ends in `AttributeError`):

  | Removed | Instead |
  |---|---|
  | `MetadataCache.get_url()` / `set_url()` | `get_record()` / `set_record()` (a sheet index record or a confirmed lack of coverage; the `url_cache` table is dropped on open) |
  | `WMS_LAYERS` (`GugikProvider`, `GugikNmptProvider`, `GugikOrtoProvider`) | no hardcoded list — layers from GetCapabilities (the provider's `LAYER_PATTERN`) |
  | `GugikProvider.FORMAT_EXTENSIONS` (also in `GugikNmptProvider`) | `get_file_extension()` (inherited from `BaseProvider`) |
  | `GugikOrtoProvider.OPENDATA_URL_PATTERN` | none — the sheet URL from the sheet index record |
  | `RETRY_BACKOFF_BASE` (`GugikProvider`, `GugikNmptProvider`, `GugikOrtoProvider`, `Bdot10kProvider`, `CorineProvider`, `SoilGridsProvider`) | `kartograf.transport.http.RETRY_BACKOFF_BASE` (one backoff for all); the providers' `MAX_RETRIES` points to `transport.http.MAX_RETRIES` (3) |
  | `CorineProvider.DLR_YEARS` | none (dead code) |
  | `SoilGridsProvider.TERYT_WMS_ENDPOINT` | none — `download_by_teryt()` raises `NotImplementedError` |

- **Auth proxy: the `/token` endpoint and
  `AuthProxyClient.get_access_token()` removed** — they handed the raw token to the
  client process, which contradicts the proxy's role (credential isolation, [ADR-002](DECISIONS.md#adr-002-auth-proxy-for-isolating-clms-credentials)). The token
  goes solely to `*.copernicus.eu` and `*.eea.europa.eu` hosts: `/proxy`
  and `/download` accept only `https` (any other scheme = 403), `/proxy`
  rejects (403) every host outside the list (until now it downloaded from any URL
  of the client), and `/download` forwards the request to an `https` host outside the list
  WITHOUT the `Authorization` header (a CLMS presigned `DownloadURL` may be on a CDN)
  (A4-10).
- **The `kartograf.cli.commands` facade no longer re-exports the command
  implementations** — an import from the facade ends in `ImportError`; the canonical ones are the
  `cli/*_cmd.py` modules: the public `cmd_landcover_download`,
  `cmd_landcover_list_layers`, `cmd_landcover_list_sources`,
  `cmd_soilgrids_hsg` and the private `_cmd_download_bbox`,
  `_cmd_download_geometry`, `_download_godlo_list`,
  `_create_provider_and_storage` (from `kartograf.cli.download_cmd`). The facade
  keeps `main`, `create_parser`, the dispatchers `cmd_parse`, `cmd_download`,
  `cmd_landcover`, `cmd_soilgrids`, `cmd_cache`, `create_progress_callback`
  and the `format_*` formatting helpers (A5-1, K9).
- **`NoCoverageError` is a subclass of `DownloadError`** (`except DownloadError`
  catches both), and `GridMismatchError` is a subclass of `ValidationError`.
- **`import kartograf` eagerly loads `rasterio`** (GDAL/PROJ) — the CZ exports
  in `__init__.py` import `providers/cuzk/client.py`, which imports
  `rasterio` at module level; the cost is approx. +60 ms on import. A broken
  GDAL/PROJ (e.g. a missing native library) breaks `import kartograf` itself,
  not only the first raster call — relevant for Hydrograf/Hydrolog
  ([ADR-023](DECISIONS.md#adr-023-cuzk-engine-cz-crs-policy-and-evrf20075621-stage-1), "Additional findings" item 2).

#### CLI and behaviour
- **The default country is `--country auto`** — in 0.6.1 the `--country` option
  did not exist and every task went to GUGiK. For `--bbox`/`--geometry` without an explicit
  `--country`: an area crossing the envelopes of two countries is downloaded
  from EACH of them (separate files and sidecars, shared
  `extra.parent_request`); the CZ envelope is RECTANGULAR (it reaches 18.86 E
  and 51.06 N), so a task from southern Poland additionally gets a file
  and sidecar from CUZK (outside the actual border a same-nodata raster with `Warning:`,
  not an error) — workaround: explicit `--country pl`. Options without a Czech
  counterpart resolve the country to `pl` (details in Added, "Country selection")
  (A6-3, N6-2; [ADR-023](DECISIONS.md#adr-023-cuzk-engine-cz-crs-policy-and-evrf20075621-stage-1) points 4-5).
- **Downloading a hierarchy or a list of sheets with failures ends with code 1**
  and `Error: N z M arkuszy nie pobrano (blad pobrania, nie brak danych):
  <sheets> — ponow pobranie` with the full list — previously: code 0 despite
  missing sheets; applies to sheet code and `--bbox`/`--geometry` (A2-3).
  A mere lack of coverage for some sheets gives `Warning:` and code 0 (Added, "NMT PL").
- **Lack of source data is a `NoCoverageError`, not a silent substitute:** when
  selecting a GUGiK sheet, instead of a PL-1992 file under a PL-2000 sheet code, a file
  of 0.5 m for a 1 m task, or a child sheet; for PL-2000 1:10000
  with only children, the hint `--scale 1:2000`. A failure of the sheet index layer
  or GetCapabilities is a `DownloadError` instead of falling back to an older
  campaign or a hard-coded list of layers (K3, K4, S4).
- **The CLI rejects `--product nmpt --resolution 5m` and `--product orto
  --vertical-crs ...`** instead of silently ignoring them (V2-N1).
- **Removed the `GML` format** — `--format GML`, the entry in `landcover
  list-sources` and `get_supported_formats()`; it was never implemented
  (the task ended with a GPKG file) (A6-2).
- **Sheet selection from an EPSG:2180 bbox crossing the 19°E meridian returns
  more sheets** — the WGS84 envelope is computed from densified edges (description
  in Fixed); redundant sheets outside the bbox are possible.
- **HSG: canonical USDA triangle thresholds** ([ADR-025](DECISIONS.md#adr-025-texture---hsg-mapping-and-the-canonical-usda-triangle-070-audit)) — the oblique boundaries of the standard
  (`silt + 1.5*clay`, `silt + 2*clay`) replaced the approximations by
  vertical/horizontal lines, the rules are in one place, so
  `classify_usda_texture()` (scalar) and `classify_usda_texture_array()`
  (array, used by `calculate_hsg_by_bbox`) give identical results
  (equivalence pinned by a test over the whole simplex at 1% steps). Effect on 5151
  simplex points, "was -> is":

  | HSG change | points | share of simplex | texture change |
  |---|---|---|---|
  | A -> B | 136 | 2.64% | `loamy_sand` -> `sandy_loam` |
  | C -> B | 85 | 1.65% | `sandy_clay_loam` -> `loam` (36), `sandy_clay_loam` -> `sandy_loam` (28), `clay_loam` -> `loam` (21) |
  | D -> C | 5 | 0.10% | `sandy_clay` -> `clay_loam` |
  | **total** | **226** | **4.39%** | (the texture class changes for 427 points = 8.29%) |

  Each change is by exactly one group. `TEXTURE_TO_HSG` is unchanged
  (a deliberate, documented deviation from TR-55: `sandy_loam`=B,
  `clay_loam`/`silty_clay_loam`=C) (A4-4, A4-8).
- **HSG: nodata pixels get 0 ("no data")**, not group B (details
  in Fixed).

### Migrating from 0.6.1
- **The existing `data/` cache is not reused** — NMT/NMPT/orthophoto sheets
  from 0.6.1 (`nmt_1m/`, `nmt_5m/`, `nmpt/`, `orto/`) are downloaded again,
  even after manually moving them to the new segments (a plain file in the standard path
  without a sidecar with `extra.link` is unknown, [ADR-030](DECISIONS.md#adr-030-campaign-strategies-newestall---min-year-and-the-kampanie-layout-with-a-hard-link)). Manual
  migration does not save transfer: plan the space and time of the first
  download, remove the old directories after it. The `landcover/` directory is unchanged
  (file names — the point below). Table of
  directory correspondence (e.g. for your own scripts reading `data/`):

  | Old path | New path |
  |---|---|
  | `nmt_1m/` (1992 sheet codes) | `nmt/pl_1992_1m_<vcrs>/` |
  | `nmt_1m/` (2000 dotted sheet codes) | `nmt/pl_2000_1m_<vcrs>/` |
  | `nmt_5m/` | `nmt/pl_<crs>_5m_evrf2007/` |
  | `nmpt/` | `nmpt/pl_<crs>_1m_<vcrs>/` |
  | `orto/` | `orto/pl_<crs>/` (CIR: `orto/pl_<crs>_cir/`, B/W: `orto/pl_<crs>_bw/`) |
  | `laz/` (0.7.0-dev only) | `laz/pl_<crs>_<vcrs>/` |
  | `cz_dmr5g/` (0.7.0-dev only) | `nmt/cz_dmr5g_<vcrs>/` |
  | `cz_dmr4g/` (0.7.0-dev only) | `nmt/cz_dmr4g_<vcrs>/` |

  The old `nmt_5m/`, `nmpt/` and `orto/` held both sheet systems together, so
  one old directory corresponds to two segments.
- **CORINE/SoilGrids files in `landcover/`** have new names with parameters
  (`soilgrids_bbox_<coords>.tif` -> `soilgrids_<property>_<depth>_<stat>_bbox_<coords>.tif`,
  `corine_land_cover_bbox_<coords>.tif` -> `corine_<year>_bbox_<coords>.tif`;
  likewise `godlo_<sheet_code>`). An old SoilGrids file does not say which
  parameter it concerns (the sidecar did not record it), so it is safer to download
  again than to rename; a CORINE file can be renamed manually
  if the vintage is known (in 0.6.1 the default is 2018). Scripts composing
  the result name should take the path returned by `LandCoverManager.download()`
  (CLI: `Downloaded to:`). BDOT10k is unchanged.
- **Imports** — provider modules have moved (no shims); the private
  `Bdot10kProvider._get_teryt_for_point()` still exists:

  | Old import | New import |
  |---|---|
  | `kartograf.providers.gugik` | `kartograf.providers.pl.gugik` |
  | `kartograf.providers.gugik_nmpt` | `kartograf.providers.pl.gugik_nmpt` |
  | `kartograf.providers.gugik_orto` | `kartograf.providers.pl.gugik_orto` |
  | `kartograf.providers.bdot10k` | `kartograf.providers.pl.bdot10k` |
  | `kartograf.providers.landcover_base` | `kartograf.providers.base` |

  Simplest: `from kartograf import Bdot10kProvider` (and the other classes).
- **A single NMT raster for an area** — instead of assembling the mosaic yourself (or
  with `kartograf.transport.mosaic.mosaic_and_crop`, which is NOT
  exported in `kartograf` and is an internal step) use
  `kartograf.download_pl_cutout` (EVRF2007/KRON86, 1 m/5 m, target
  EPSG:2180/5514/3045; a sheet without data = nodata + `missing_sheets`);
  with your own provider, session or `MetadataCache` — the steps
  `prepare_pl_cutout` -> `select_pl_cutout_sheets` ->
  `run_pl_cutout(provider=...)`.
- **Other consumer-visible changes:** a sidecar `<file>.meta.json`
  next to every downloaded file (a consumer, e.g. Hydrograf, reads the English
  keys of [ADR-031](DECISIONS.md#adr-031-identifier-language--english-sidecar-from-070-apicli-until-v100)); `except DownloadError` also catches `NoCoverageError`;
  `import kartograf` requires a working `rasterio`; arguments of
  `download_by_teryt` after `timeout` are keyword-only; in the CLI, for tasks
  from southern Poland pass `--country pl` if the CUZK file is
  not needed.
- **Data from the 0.7.0-dev development versions** (does not concern 0.6.1 users):
  - `laz/`, `cz_dmr5g/`, `cz_dmr4g/` can be moved according to the table above —
    they are skipped solely on the existence of the file (no campaign); read `<vcrs>`
    from the sidecar (`vertical_crs`). The earlier flat layout of CZ cutouts
    (`cz_dmr5g_<coords>.tif` in the output root) was replaced by
    `<segment>/bbox/<coords>.tif`.
  - CZ rasters and PL cutouts -> EPSG:5514 with the sidecar `S-JTSK to ETRS89 (3)`
    were computed with the Slovak operation EPSG:4829 — they may be shifted by 1-5 m
    (e.g. 1.25 m to the south for TM33 tiles, 4.92 m in western Czechia).
    The CLI prints `Info:` when skipping them, but does not rebuild
    automatically: rerun with `--force`.
  - PL cutouts built before the crop was snapped to the sheet grid have
    content shifted by a fraction of a pixel and the same file names — rebuild
    with `--force` (also downloads the sheets again) or, more cheaply: delete only the cutout
    file and run without `--force` (cached sheets will be used).
  - Sidecars with Polish keys are not migrated: a campaign sidecar without
    `extra.campaign.pzgik_date` yields the link key from the directory name
    (a lower estimate), `sheet_sources` entries without `sheet` do not count
    as incomplete sheets when skipping a cutout, and a
    `record_cache`/`campaigns_cache` entry with Polish keys is a cache
    miss (the sheet index is queried again, the entry overwritten). Refreshing
    sidecars: `--force`.
  - Record cache entries from before the `NoCoverageError.hints` hints have no
    hints until the TTL expires (7 d).
  - A symlink in the standard path (from before erratum 4 of [ADR-030](DECISIONS.md#adr-030-campaign-strategies-newestall---min-year-and-the-kampanie-layout-with-a-hard-link)) is an unknown
    path; the campaign file is local, so `newest` does not download it,
    it only replaces the symlink with a hard link.

### Added

#### Czechia (CUZK, stage 1)
- **`providers/cuzk/`:** `CuzkClient` — the first descriptor-driven
  engine (URLs solely from `AccessChannel.endpoint`): `query()`
  with pagination and a client-side filter for redundant selection,
  `export_image()` with tiling and CRS override, `fetch_file()` (ZIP
  openzu -> TIFF+TFW); `SheetIndex`/`SheetInfo` — SM5/TM33 sheet index
  from KladyMapovychListu (SM5 sheet by sheet code: `SheetIndex.sm5_sheet`);
  `CuzkDmrProvider` + the factory `create_dmr_provider` (one place for Czech
  defaults) — DMR 5G (2 m, TM33 sheet code) and DMR 4G (5 m, SM5 sheet code), bbox via
  `exportImage`; repair of CRS metadata in DMR4G-TIFF files and in `exportImage`
  results. `nmt` only; `nmpt`/`orto`/`laz` for CZ are stage 2.
- **`exportImage` natively in EPSG:5514:** the CUZK server receives tasks
  only in the native CRS (descriptors `server_reprojection=False`,
  A1-6). The service ceiling is 15000 x 4100 px, the real barrier ~8 Mpx — the client
  tiles with a budget of 4 Mpx per request, tiles anchored at the task's NW
  corner (the last mosaic row without `-9999`, seams bit for bit, no
  content shifts between tiles). The pixel is exactly 2 m/5 m (snap from the
  NW corner, also for a single cutout); the result bbox may differ
  from the task by <= half a pixel on the E/S edges. A damaged tile ends
  with a `DownloadError` with the output file cleaned up (A3-1, A3-3, K6, N3).
- **Local reprojection with a pinned operation ([ADR-024](DECISIONS.md#adr-024-reprojection-of-cz-content-only-locally-no-imagesr--native)):** `--target-crs`
  and the TM33 tile (warp to the EPSG:3045 grid; the SM5 sheet is 1:1) are computed by
  `rasterio.warp` with a forced operation pipeline (`COORDINATE_OPERATION`),
  shared with the PL path (`transform/raster.warp_to_grid`). The S-JTSK ->
  ETRS89 step is the Czech EPSG:1622/1623 (1.0 m), not the Slovak EPSG:4829.
  Tiling and mosaic on the native side (before the warp — seams are not
  baked in by interpolation), nodata does not enter interpolation, atomic
  write; a failed reprojection (also with `--force`) does not delete the previous
  cutout/tile. A lack of a safe horizontal operation aborts in the provider
  constructor, before any transfer; horizontal policies pass `probe_point`,
  so a foreign country's local grid (e.g. `sk_gku`) returning `inf` is
  rejected (K2, A1-2).
- **Vertical transformation Bpv -> EVRF2007** (optional, `--vertical-crs
  EVRF2007`): EPSG:8357 -> EPSG:5621, pinned operation 0.1 m, offset
  +0.11..+0.15 m increasing S->N, computed per pixel; a raster without a
  geotransform is rejected (A3-5). `KRON86` for CZ is
  unreachable (GUGiK grids are not public).
- **`core/parser_tm33.py` — `ParserTM33`:** a computable grid of 2x2 km TM33 tiles
  (EPSG:3045, sheet code `{E_km}_{N_km}` = SW corner; odd
  kilometres, e.g. `301_5550`, are invalid), modelled on `Parser2000`;
  in `parser_registry` as `cz_tm33`/`cz_sm5` (before the pl1992 fallback;
  patterns `CZ_TM33_PATTERN`/`CZ_SM5_PATTERN`).
- **Registry:** descriptors `cz.cuzk.dmr5g`/`cz.cuzk.dmr4g`, `CountryProfile`
  for CZ (rectangular envelope in EPSG:4326, [ADR-023](DECISIONS.md#adr-023-cuzk-engine-cz-crs-policy-and-evrf20075621-stage-1)), `all_countries()`;
  `AccessChannel.endpoint` — the only source of URLs for descriptor-driven
  engines (PL channels have `endpoint=""`, the source of truth is the provider
  constants).
- **An SM5 sheet code without `--resolution` downloads 5 m** (also under `--country
  auto`); an explicit `--resolution 2m` with an SM5 sheet code is an `Error:` (code 1) before
  the provider is created, without network. TM33 tile and CZ `--bbox`/`--geometry`:
  default 2 m (or 5 m). Library: `CuzkDmrProvider`/
  `create_dmr_provider` are bound to the resolution and for SM5 require
  `resolution="5m"`.
- **CZ `--bbox`/`--geometry` always gives a single cutout**
  `<segment>/bbox/<coords>.tif` (e.g.
  `nmt/cz_dmr5g_bpv/bbox/-447000_-1114000_-446000_-1113000.tif`); a failed
  cutout does not leave an empty `bbox/` directory.
- **`Downloading ...` in the CZ path only at the start of the transfer** (sheet code,
  `--bbox`/`--geometry`, also under `auto`): an unknown SM5 sheet, a failure of the
  index query or an invalid TM33 tile gives only `Error:`.
  Library: `CuzkDmrProvider.download`/`download_bbox` accept a
  keyword-only `on_download: Callable[[], None] | None`, called once, after
  validations, right before downloading the SM5 file / the first `exportImage`.
- **SM5 index in the cache:** table `sheet_cache` (TTL 30 days),
  `kartograf cache stats` prints `Sheet entries`; `--force` queries the index
  again and stores it (`MetadataCache(refresh=True)`, D16).
- **CZ sidecar:** `transform.horizontal = "pinned: <operation description>
  (<precision> m)"` symmetrically to `transform.vertical` — also for TM33
  tiles downloaded by sheet code (the 5514 -> 3045 reprojection is described); the SM5 path
  (openzu files in 5514) has no horizontal part; `extra.cz_share`.

#### Country selection (`--country`) and border areas
- **`--country {pl,cz,auto}`** (default `auto`): sheet code — country
  from the sheet code format; area — every country with an intersecting
  rectangular envelope (under `auto` clipped to it), separate files with
  a shared `extra.parent_request` (the original task bbox, its CRS and
  the **attempted** — not necessarily downloaded — countries), without
  merging PL+CZ (R6). Sheet-code mode does not get `parent_request`.
- **PL-only options resolve `auto` to `pl`:** `--product nmpt|orto`,
  `--system`, `--vertical-crs KRON86`, `--resolution 1m` on a disputed
  area give `Info: --country auto -> pl (...)` on stderr (also with
  `-q`) instead of code 1 ([ADR-023](DECISIONS.md#adr-023-cuzk-engine-cz-crs-policy-and-evrf20075621-stage-1) point 5, N6-2). Options that cannot
  be resolved for a country (`--resolution 2m`/`--vertical-crs Bpv`
  on an area reaching PL; `--product` other than `nmt`, `1m`,
  `KRON86`, `--system` for CZ) are rejected before the download with
  a hint to give an explicit `--country`; `--product laz` on an area
  reaching CZ — `Error:` with the hint `--country pl`. `--target-crs`
  works for both countries and does not decide the selection.
- **Clipping to the envelope** prints `Info:` only when it really limits
  the download (`--geometry` without `--target-crs` determines the PL sheets
  from the whole geometry — no Info for PL; part of CZ may be clipped);
  untouched PL edges remain original (no widening through a CRS round-trip).
  Cutouts carry the clipped extent in the file name and `request.bbox`, the
  `--bbox` list mode determines sheets from the clipped bbox (sidecars with
  `request.sheet`); explicit `--country pl` does not clip. A bbox entirely
  outside the envelopes = `Error:` code 1 without network access (S3).
- **Exit codes:** 0 when at least one country
  delivered a result; failure of the other gives
  `Warning: czesc <country> zadania zakonczyla sie bledem (patrz Error wyzej) — pobrano <country>; kod 0 (...)`
  (without guessing the cause: no coverage or a source failure);
  code 1 when all countries failed or `--country` was explicit (A3-2,
  [ADR-023](DECISIONS.md#adr-023-cuzk-engine-cz-crs-policy-and-evrf20075621-stage-1) point 4). A PL/CZ cutout entirely nodata gives `Warning:`
  and code 0 (N2). `Info:`/`Warning:` go to stderr despite `-q`.
- **`--bbox-crs`** also accepts `EPSG:5514` (S-JTSK) and `EPSG:3045`
  (ETRS89 / UTM 33N) alongside `EPSG:2180`, `EPSG:4326`, `EPSG:2176-2179`
  (give negative Krovak bboxes as `--bbox=...`). A bbox or geometry file
  in a Czech CRS leaves Krovak through a pinned operation, not the default
  transformer (for PL the grid and cutout name would otherwise be shifted
  by approx. 1.2 m); `parent_request.bbox_crs` then carries the file CRS.
- **`--target-crs {EPSG:2180,EPSG:5514,EPSG:3045}`** in `--bbox`/`--geometry`
  mode for both countries (CZ: `exportImage` cutout, PL: merged
  cutout); sheet code + `--target-crs` = error. On the border,
  `--country auto --target-crs` produces two cutouts PL+CZ with a
  shared `parent_request`. `--vertical-crs {KRON86,EVRF2007,Bpv}`.
- **Default values per country:** `--resolution`/`--vertical-crs`/`--system`
  when not given are resolved only after the country is determined
  (PL: 1m/EVRF2007/1992; CZ: 2m/Bpv, `--system` does not apply).

#### LAZ — LIDAR point clouds (ADR-029)
- **`GugikLazProvider`** — `.laz` files (ALS measurement data) via
  **WFS** (`DanePomiaroweLidarEVRF2007` / `DanePomiaroweLidarKRON86`),
  area discovery: sheet code (<= 1:10000) / `--bbox` / `--geometry` ->
  EPSG:2180 bbox -> `discover_tiles()` (WFS GetFeature). WFS BBOX and
  envelope in axis order (N,E), an intersection guard rejects tiles
  outside the area (K1). Tiles are finer than 1:10000; the tile sheet
  code is a label (not parsable), `url_do_pobrania` is taken directly
  from WFS. WFS metadata: `akt_rok`, `akt_data`, `char_przestrz`
  (density), `uklad_xy`, `czy_ark_wypelniony`, frame `msGeometry`.
- **Tile selection by area coverage** (default, without `--year`): tiles from
  the newest `akt_rok` (within a year the newer `akt_data`); an older tile is
  skipped when its common part with the area is covered by the already selected
  tiles (frames in EPSG:2180, each +1 m tolerance, `COVERAGE_TOLERANCE_M`), so
  PL-1992 and PL-2000 of the same place do not duplicate. A tile contributing
  an uncovered piece stays (whole); a tile with `czy_ark_wypelniony=NIE`
  does not displace older ones; a tile whose frame does not intersect the
  area (only the envelope) is skipped. `--year` = only that year, coverage
  dedup within the year. Skipped tiles: `Info:` on stderr (also with `-q`),
  in the library `superseded`. New module `core/coverage.py` (intersection,
  difference and buffer of convex polygons, without new dependencies).
- **Vintages:** the list of years exclusively from WFS GetCapabilities
  (`_fetch_available_years`/`_get_available_years`, in-memory cache of successful
  responses only; failure = `DownloadError`). An explicit `--year` is checked
  against the GetCapabilities of the given service before GetFeature: a
  non-existent year = `rocznik ... nie istnieje w usludze ... (dostepne: ...)`
  without a retry suggestion; a vintage discovery failure =
  `DownloadError` with the year and information about an incomplete result;
  `No LAZ tiles found` means a complete set of correct responses (N7).
- **CLI:** `kartograf download <sheet_code|--bbox|--geometry> --product laz`
  with flags `--year`, `--vertical-crs` (default EVRF2007),
  `--min-density` (NOMINAL density from WFS — the actual one is
  sometimes several times higher, E16), `--campaigns`, `--min-year`;
  parallel download (`--workers`), skipping existing files. Failure
  of even one tile = `Error: N z M kafli LAZ nie pobrano ...`
  with the FULL list, code 1 (downloaded tiles stay).
- **Layout:** `laz/pl_<crs>_<vcrs>/<hierarchy of sheet code>/<original name>.laz`,
  `<crs>` per tile from `uklad_xy` (`LazTile.uklad`); an unrecognised
  value = `ValidationError`, and discovery skips such a tile with a
  warning in the log (without guessing from the sheet code format).
  `FileStorage.get_raw_path(..., uklad=)` — path for a non-parsable sheet
  code without `SheetParser`; the same segment as the CLI is given by
  `uklad=tile.uklad`, without it the CRS follows from the sheet code format.
- **Library API:** `kartograf.download.laz` — `download_laz_area(bbox, ...)`,
  `run_laz_download(selection, ...)`, `LazDownloadResult`
  (`downloaded`/`skipped`/`failed`/`superseded`), `LazTileFailure`,
  `write_laz_sidecar`; `GugikLazProvider.select_tiles(...)` returns
  `LazTileSelection` (`tiles`, `superseded` = `SupersededLazTile`),
  and `discover_tiles` = `select_tiles(...).tiles`; `select_tiles`
  validates `min_year` like `DownloadManager`. `LazTile` with fields
  `footprint` (frame in EPSG:2180, axes E,N), `date`, `full_sheet`
  (with default values). Exports in `kartograf`: `GugikLazProvider`,
  `LazTile`, `LazTileSelection`, `SupersededLazTile`, `download_laz_area`,
  `run_laz_download`, `LazDownloadResult`, `LazTileFailure`. A tile failure
  is not an exception (`result.failed`). One HTTP session per thread
  (`SessionPerThread`), an injected session (`session=`) always wins.
- **Tile sidecar:** `request.year`/`request.min_density` (when given),
  `extra.tile_sheet`, `extra.year`, `extra.nominal_density`; in
  `--bbox`/`--geometry` mode `extra.parent_request` (bbox in the given
  CRS, `countries: ["PL"]`). A provider without `descriptor_key` gets
  `pl.gugik.laz`; a failed write logs `kartograf.sources.sidecar`.

#### PL cutout `--target-crs` (ADR-027)
- **CLI:** `--target-crs` with PL `--bbox`/`--geometry` gives one merged
  GeoTIFF `nmt/pl_1992_<res>_<vcrs>/bbox/<coords>.tif` (GUGiK sheet mosaic +
  crop + local warp with a pinned operation). Only `nmt` and PL-1992; readable
  errors for a sheet code, `--product nmpt|orto|laz`, `--system 2000`.
- **`EPSG:2180`** = crop on the sheet pixel grid (area extended outwards
  by < 1 px, values 1:1, `transform: null`, the file name carries the task
  coordinates). GUGiK sheet pixel corners lie halfway between multiples
  of the pixel (5 m: 5k + 2.5 m; 1 m: k + 0.5 m), some 5 m sheets of the
  2022 campaign have a different phase: sheets with different phases give
  `GridMismatchError(ValidationError)` with `.off_grid` and code 1 with a
  hint to use a different `--target-crs`. **Another target** — W1: warp of
  each sheet separately, phase deviations in `extra.off_grid_sheets` (S5).
- **Sheet selection** (`select_pl_cutout_sheets`) has a margin of 1 pixel (bbox mode and
  the R-01 sum); `--geometry` with `EPSG:2180` (without the R-01 sum) has no margin —
  the outermost column or row may be nodata ([`docs/ARCHITECTURE.md` 4.3](ARCHITECTURE.md#43-pl-bbox--geometry-with---cutout-adr-035-adr-038-adr-042-d14)). `--geometry`
  covers the WHOLE envelope of the geometry without masking, and with reprojection
  the sheets are the sum of the sheet codes of the geometry and of the envelope with
  a margin (envelope filled with data; cost: with a sparse geometry the sheets of the
  whole envelope are downloaded). A sheet issued by the sheet index in the PL-2000
  system under a PL-1992 sheet code ends the build with an error with a description;
  an old PL-2000 sheet is not mixed into the PL-1992 cache — remove it and retry.
- **Data gaps:** a sheet without GUGiK data (`NoCoverageError`) = nodata +
  `Warning:` + `extra.missing_sheets` (`PlCutoutResult.missing_sheets`);
  another download failure = code 1; an area without data in
  any sheet = `ValidationError`. A result entirely empty despite
  downloaded sheets: `PlCutoutResult.all_nodata=True`, `Warning:`,
  `extra.all_nodata: true` (E15). Sheets of an incomplete campaign:
  `extra.sheet_sources[].full_sheet`, `PlCutoutResult.partial_sheets`,
  an empty cutout from them warns about an incomplete campaign, not about
  missing data (E13). A local campaign used on a sheet index failure:
  `PlCutoutResult.unverified`, `extra.unverified_sheets`, `Warning:` (I-1).
- **Skipping an existing result:** based on file existence alone;
  `PlCutoutResult(skipped=True)` restores `missing_sheets`, `off_grid_sheets`
  and `all_nodata` from the sidecar (without reading the raster), the CLI
  repeats the warnings. Reused sheets append `extra.parent_requests` without
  losing the original `parent_request`. `--force` rebuilds the cutout and
  downloads its sheets again; a cheaper rebuild: remove the cutout alone.
- **Campaigns:** a cutout is always `newest` and reads sheets
  through links; `--campaigns all` or `--min-year` with
  `--target-crs` = `Error:` code 1 before network access.
- **Library** (`kartograf.download.cutout`, export in `kartograf`):
  `download_pl_cutout(bbox, target_crs, ..., cache=)` and the steps
  `prepare_pl_cutout` (fail-fast, no network; non-factual vertical =
  `ValidationError`) -> `select_pl_cutout_sheets` -> `run_pl_cutout`
  (does not accept `campaigns`), types `PlCutout`, `PlCutoutSheets`,
  `PlCutoutResult`. The CLI is a wrapper over these functions.
  `run_pl_cutout` with an injected provider with a different vertical
  or resolution ends with `ValidationError` before the download. A bbox
  in a Czech CRS with a lower-case label or with spaces (`"epsg:5514"`)
  leaves Krovak through the pinned operation like `"EPSG:5514"` (m-2).
- **Mosaic and resources:** sheets wrapped in VRT with explicit EPSG:2180
  and Float32 (an ASC sheet with integers only does not turn the
  mosaic into Int32, sheets with and without `.prj` mix), source list
  sorted; sources opened lazily (a cutout from > 1024 sheets does not
  end with "Too many open files"; Linux descriptor limit 1024, macOS
  256); the intermediate mosaic file compressed (deflate, 512 px tiles,
  BigTIFF when needed). Before network access a free-space check — a
  LOWER estimate (result + sheets without a file in the standard path,
  pre-counted; under `newest` a sheet with a newer or removed campaign
  will be downloaded despite the link), `Info:` for cutouts >= 1 GiB,
  no hard limit. Both write paths are atomic: a failed build does
  not destroy the previous file and does not leave an empty `bbox/`.

#### GUGiK campaigns (ADR-030)
- **CLI `--campaigns {newest,all}`** (default `newest`) and **`--min-year YYYY`**
  (1900..2100, otherwise `Error:` without network access); PL only (GUGiK).
  `newest` = the [ADR-028](DECISIONS.md#adr-028-choosing-the-gugik-sheet-index-record-and-extrasource) rule, resolved on every run (network after the 7
  d cache expiry), downloads only missing campaigns. `all` = EVERY record
  after the hard ADR-028 filter from all layers, without a limit on the
  number of campaigns (`logger.info` with the count, once per sheet).
- **`--min-year`** = a bound on the year of `aktualnosc` (not `dt_pzgik`),
  for both strategies; a record without a determined year does not
  meet it (`all`: skipped; `newest`: `NoCoverageError` "starsza niz
  min_year" with the date of that campaign, list/hierarchy: status
  `no_coverage`). The year from the layer name serves only in `all` to
  skip a layer query (upper year < bound); `Starsze` is always queried.
- **Layout:** `<segment>/kampanie/<date>_<id>/<hierarchy of sheet code>/<sheet_code>.<ext>` +
  `.meta.json`; `<date>` = `aktualnosc` of the record, `<id>` = the first numeric
  segment of the file name in the URL, otherwise `u` + 8 hex characters of `sha1(URL)`.
- **Standard path link:** once per sheet after collecting
  campaigns, hardlink, and when unavailable — a copy with
  `Warning: hardlink niedostepny na tym systemie plikow — sciezka standardowa jest KOPIA najnowszej kampanii dla N arkuszy (...) (extra.link=copy)`
  (code unchanged). No symlinks (erratum 4: a symlink from Linux on
  an SMB share is unreadable for Windows clients, and shares limit
  the target length). The standard path sidecar is a regular file with
  `extra.link` (`hardlink`/`copy`) and `extra.link_target` (the only
  source of the target). The link is repointed only to a campaign with
  the key `(aktualnosc, dt_pzgik, url)` strictly greater than the key of
  the current target (from the sidecar, and when unreadable — from the
  directory name); otherwise unchanged (never backwards). Existence check:
  target from the sidecar (`samefile` for a hardlink); a removed campaign
  directory or a missing sidecar = missing file (re-download/re-link).
- **Format from the record's `format` field** (not from the URL extension); the file always
  has the canonical extension `.asc`/`.tif` (record 72675 with a `.xyz` URL is
  AAIGrid = an ordinary `.asc` campaign); no field (orthophoto, old cache entries) =
  the product's default format. After download the content is verified (AAIGrid
  header / TIFF signature); an unknown format or mismatched content =
  campaign failure (`DownloadError` with the format name, file removed), never
  a silent `.asc`. A campaign file without a sidecar (interrupted run) undergoes
  content verification before the sidecar is recreated.
- **The campaign file sidecar is mandatory** (`emit_sidecar(required=True)`,
  atomic write): a write failure = campaign failure (data file removed,
  link not moved); other sidecars are best-effort.
  `extra.campaign` = `{id, date, survey_work_id, source, full_sheet,
  pzgik_date}`, `request.campaigns` always, `request.min_year` only when
  given.
- **Failures:** partial failure of `all` on a sheet (e.g. an invalid
  `aktualnosc` of one campaign) = code 1 with the full list, the remaining campaigns
  downloaded, link to the newest valid one; a link failure (even of a
  copy) = sheet failure (code 1, the list continues also with
  `--workers 1`, downloaded campaigns remain). Race without locks: parallel
  calls on the same path may temporarily leave the link on an
  older campaign; the next `newest`/`all` repairs it (files
  in `kampanie/` untouched).
- **Sheet index outage with `newest` (I-1, erratum 5):** a TRANSPORT error
  of record resolution (network, HTTP 429/5xx; not lack of coverage, not other
  4xx or an OGC report) on a sheet with an existing local campaign is not
  a failure — the sheet is skipped using the local campaign (link unchanged),
  `Warning: <sheet_code>: skorowidz GUGiK niedostepny — uzyto lokalnej kampanii
  bez sprawdzenia nowszej (...)` on stderr also with `-q` (list: one
  `Warning:` with the sheet codes), code unchanged. `--campaigns all`, `--min-year`,
  `--force` and no local campaign — an error as before.
- **`all` summary** (without `-q`, also a single sheet code): `Downloaded
  <n> campaign files for <m> sheets to <dir> (<k> already existed)`
  (n = downloaded, k = already local).
- **CZ and LAZ:** a task without PL (a CZ sheet code also under `auto`, area/geometry
  with explicit `--country cz`, an entirely Czech area under `auto`) with campaign options
  = `Error: CZ (CUZK) nie ma kampanii — --campaigns all/--min-year
  dotycza tylko PL` (code 1, no network); an area under `auto` with PL and CZ = one
  `Info:`, CZ is downloaded as usual (current version of CUZK data). LAZ:
  `--campaigns all` = all tiles whose frame intersects the area, without
  [ADR-029](DECISIONS.md#adr-029-choosing-laz-tiles-by-area-coverage-and-downloading-laz-in-the-library) deduplication (a tile intersected only by the envelope is skipped);
  `--min-year` = lower bound of `akt_rok`; `--min-year` and `--year`
  are mutually exclusive (`Error:`); LAZ without links.
- **Library:** `DownloadManager(campaigns=, min_year=)`,
  `DownloadManager.last_sheet` (`SheetFetch`: `godlo`, `path`, `skipped`,
  `downloaded`, `reused`, `link`, `unverified`), `DownloadResult.
  campaign_files`, `reused_campaign_files`, `copied`, `unverified` (sheet code ->
  error content); exports `kartograf.CampaignRef`, `kartograf.SheetFetch`;
  modules `download/campaigns.py` (`CampaignRef`, `validate_campaign_args`,
  `verify_file_format` — read `OSError` as `DownloadError`)
  and `download/links.py`; `FileStorage.get_campaign_path`,
  `FileStorage.list_files(campaigns=)`. PL providers: `resolve_campaigns`,
  `download_record`, `record_source`, `_resolve_record(parser, timeout,
  query)`; sheet index: `select_campaign_records`, `layer_upper_year`,
  `LAYER_FAMILY` (a layer from the product family outside `LAYER_PATTERN` =
  `logger.warning`, not queried). A library without `MetadataCache`
  queries the sheet index on every `download_sheet` (also for an already
  downloaded sheet) — pass the cache to the provider.
- **Cache:** table `campaigns_cache` (list of a sheet's campaigns, TTL 7 days,
  `--min-year` outside the key; after a partial scan it serves only bounds
  >= the scan bound, a lower one = rescan), `kartograf cache stats`
  prints `Campaign entries`.

#### NMT PL and the GUGiK sheet index
- **`NoCoverageError(DownloadError)`** — the source has no data for the sheet
  (all sheet index layers responded); `DownloadResult.no_coverage`
  (subset of `failed`), hints `NoCoverageError.hints` /
  `DownloadResult.no_coverage_hints`.
- **PL sheet list** (`--bbox`/`--geometry` without `--target-crs`, also
  sheet code hierarchy): missing data for one sheet does not interrupt the others
  (R5 tries all, regardless of `--workers`); `NoCoverageError` =
  `Warning:` and `DownloadProgress.status == "no_coverage"` (`∅` in the CLI);
  >= 1 file and only missing coverage -> code 0, all without data or
  a hard failure -> code 1 with the full list. A single sheet without data ->
  code 1. Hints (e.g. `uzyj --scale 1:2000` for PL-2000 1:10000) as
  `Info:` on stderr (no duplicates, max 5 lines + "i K innych"), without a
  `Downloaded 0 ...` summary (O-3/O-6/O-7, S2).
- **Record selection ([ADR-028](DECISIONS.md#adr-028-choosing-the-gugik-sheet-index-record-and-extrasource)):** hard filter on sheet code (whole token), CRS,
  resolution 1 m/5 m, orthophoto RGB and date; in the first matching layer
  the newest `aktualnosc` wins, then `dt_pzgik`, URL, regardless of
  the full-sheet flag (K4). A record of a non-full sheet (`full_sheet:
  false`) wins when it is the newest, but the CLI prints `Warning:` (sheet code,
  list and cutout paths, also on skip), and `extra.source.full_sheet`
  records it (E13). A `NoCoverageError` hint about a sheet in another CRS
  has the form `<sheet_code> (<scale>) — uzyj tego godla lub --system X --scale Y`
  (also orthophoto; D14).
- **PL-2000 sheets published in EPSG:2180 coordinates** (observed
  in zone 7, e.g. `7.125.11.19`, `7.173.21.01`, with a non-integer `cellsize`
  0.99937 m): the sidecar records the file's actual CRS (`horizontal_crs:
  EPSG:2180`), the record's declaration in `extra.source.declared_crs`
  (`PL-2000:S7`), the file lies in the segment by sheet code; the CLI prints `Warning: N
  arkuszy GUGiK opublikowano w innym ukladzie niz wskazuje godlo: <sheet_code>
  (godlo: EPSG:2178, plik: EPSG:2180)` on stderr (sheet code, list
  and hierarchy paths, also on skip and `-q`; the fact is read from the sidecar), code unchanged;
  the library logs the same via `kartograf.sources.sidecar` (E17).
  The remaining PL-2000 sheets have the zone EPSG 2176-2179 in the sidecar (N8).
- **Orthophoto: colour variant in the path** — RGB by default
  (`GugikOrtoProvider(color="RGB")`, newest RGB record, K5) in
  `orto/pl_<crs>/`, `color="CIR"` (infrared) in `orto/pl_<crs>_cir/`,
  B/W in `orto/pl_<crs>_bw/`; new `BaseProvider.storage_variant`,
  `FileStorage(variant=...)` (E12).
- **`DownloadManager`:** `download_sheets(godla, ...)`
  and `expand_sheets(godla)` (list of sheet codes, coarser PL-1992 expanded
  to 1:10000, duplicates once; failures collected in `last_result`); `last_result`
  (`DownloadResult`: succeeded/failed/skipped/no_coverage of the last
  `download_hierarchy()`/`download_sheets()`, cleared on entry to
  `download_sheet()`/`download_hierarchy()`/`download_sheets()`; the CLI
  derives the exit code from it, A2-5); `sidecar_extra=` (fields merged into
  `extra` of every sidecar, e.g. `parent_request`); `download_sheet(on_download=)`.
- **Factory `create_nmt_provider()`** (`providers/pl/__init__.py`) — a single
  place for Polish NMT defaults; the rule "NMT 5m only in EVRF2007" in one
  place (`kartograf.providers.pl.nmt_vertical_crs`), effect: correction to
  EVRF2007 — the CLI (`--resolution 5m --vertical-crs KRON86`) prints `Info:`
  on stderr (also with `-q`), the factory logs, `prepare_pl_cutout` rejects
  a non-factual vertical CRS with `ValidationError` (D11).
- **A single parser of the GUGiK CRS value** `sources.registry.parse_pl_uklad`
  (`PL-1992`, `PL-2000:S5..S8`, whitespace trimmed) for sheet index records,
  `horizontal_crs_for_uklad` (sidecar) and `LazTile.uklad`;
  an unusual value (e.g. `PL-2000` without a zone) is rejected consistently (record
  without a CRS, LAZ tile skipped with a warning, `ValidationError`)
  (E11, D3).

#### Sidecar `.meta.json` and `data/` layout
- **Sidecar `<file>.meta.json`** after every successful download (schema
  `kartograf-meta/1`: dataset, horizontal/vertical CRS, nodata, licence,
  `request`, `kartograf_version`, `transform`, `extra`) — a contract for
  Hydrograf. A write error does not interrupt the download (exception: campaign file).
  Fields of `extra` include: `source` (origin of the sheet), `sheet_sources`,
  `missing_sheets`, `off_grid_sheets`, `all_nodata`, `unverified_sheets`,
  `parent_request`, `parent_requests`, `campaign`, `link`/`link_target`,
  `fallback`, `derived`. Common wrapper `sources.sidecar.emit_sidecar`
  (operation format `pinned_label`); `build_metadata(capability=, nodata=)`
  — explicit channel choice by capability and explicit `nodata` (CUZK `exportImage`
  returns `noDataValue: null`). PL sidecars in `--bbox`/`--geometry` mode
  have `extra.parent_request` (a grouping key shared with CZ and LAZ).
- **`kartograf_version` in the sidecar and `kartograf --version`** for `dev`
  versions give `<version>+<short SHA>` (e.g. `0.7.0-dev+6db4408`), with
  uncommitted changes in `kartograf/` with the suffix `.dirty`
  (`kartograf/_version.py::build_version`, lazy, cached per process); without
  git or outside the repository — just `__version__`. Releases, `__version__`
  and `User-Agent` unchanged.
- **Vertical CRS -> codes** (`vertical_crs_code`): `KRON86` = `EPSG:9650`,
  `EVRF2007` = `EPSG:5621` (family, shared by PL and CZ), `EVRF2007-PL` =
  `EPSG:9651` (Polish realisation), `Bpv` = `EPSG:8357` (Baltic 1957, CUZK);
  PL sidecars declare the Polish realisation (`resolve_vertical_crs`).
- **Segments from descriptors:** `SourceDescriptor.storage_subdir` is a
  template with `{uklad}`/`{vcrs}`, the path is given by `resolve_subdir(uklad=,
  vertical_crs=)` (partial filling is legal, vcrs in lower case);
  `FileStorage(vertical_crs=)` (default `"EVRF2007"`),
  `FileStorage(subdir=...)`; `{uklad}` resolved per sheet code; an unresolved
  placeholder or an empty dimension (`vertical_crs=''`, also via
  `DownloadManager` with a provider with an empty vertical CRS) = `ValidationError`
  instead of a segment `nmt/pl_1992_1m_`. A single provider segment factory
  `download.storage.storage_for_provider` and cutout name
  `download.storage.bbox_cutout_path` (PL and CZ).

#### Land cover, HSG, CORINE
- **HSG has a sidecar** (`kartograf soilgrids hsg` /
  `HSGCalculator.calculate_hsg_by_bbox`): descriptor
  `global.isric.soilgrids`, `extra.derived = "hsg"`, source layers,
  depth, statistics.
- **CORINE without CLMS credentials:** the PNG preview (WMS) sidecar declares the
  actual CRS — `EPSG:3857` (EEA Discomap) or `EPSG:4326` (DLR, year
  1990) — instead of `EPSG:3035` (CLMS GeoTIFF only) and carries
  `extra.fallback = "wms_png"` with `extra.note` "podglad WMS, nie dane".
- **`LandCoverProvider.download_by_admin_unit`/`validate_admin_unit`**
  (canonical) + `download_by_teryt`/`validate_teryt`/`source_url` as
  working compatibility aliases.

#### Metadata cache
- **`MetadataCache.get_record/set_record`** — a sheet index record
  (`{"source": ...}`) or a confirmed lack of coverage with the hint content
  (`{"no_coverage": true, "message": ..., "hints": ...}`), TTL 7 days;
  a negative hit reproduces the same `NoCoverageError`.
  `stats()["record_count"]`, `kartograf cache stats` prints `Record
  entries`. The CLI attaches the record cache in the PL paths (N6).
- **`MetadataCache(refresh=True)`** — reads = miss, writes normal;
  `--force` in the PL and CZ paths bypasses cache READ, but writes the fresh choice,
  so the next run without `--force` gets the new record (E14, D16).
- New: `MetadataCache.db_path`, `MetadataCache.error`, parameter
  `on_disabled=`, `stats()` keys `db_exists` and `error` (description
  in Changed).

#### Library and source architecture
- **`kartograf/sources/`** — source descriptors as data (zero IO on
  import): `SourceDescriptor`, `AccessChannel`, `TransportKind`,
  `LicenseInfo`, `CountryProfile` + registry (`get_source`, `sources_for`,
  `get_country`, `all_countries`, `vertical_crs_code`,
  `resolve_vertical_crs`).
- **`kartograf/transform/crs.py`** — a strict transformation policy:
  `TransformerGroup(allow_ballpark=False)`, accuracy filter, a probe
  rejecting grids of foreign countries (`inf`), `isfinite` check,
  `TransformError`/`TransformUnavailableError` with a remedy, `KNOWN_PATHS`;
  `PinnedTransform` carries a CRS pair (`src_crs`/`dst_crs`), accepts
  scalars or `numpy` arrays and exposes `gdal_operation()` (a PROJ pipeline
  for `COORDINATE_OPERATION` with axis order correction — a northing-first target
  without `axisswap` produced a raster entirely nodata); `build_pinned_transform`
  runs the probe inside the `network.set_network_enabled(...)` context;
  shared `CONTENT_POLICY` and `WARP_MARGIN_PX` for the PL and CZ paths (D9).
- **`kartograf.transform.raster.warp_to_grid`** — local raster reprojection
  (a single mosaic or a list of sheets, W1) with a forced pinned
  operation ([ADR-024](DECISIONS.md#adr-024-reprojection-of-cz-content-only-locally-no-imagesr--native)).
- **`kartograf/transport/`** — `download_to()` and `get_with_retry()` (described
  in Changed, "HTTP transport") and `mosaic_and_crop()` (rasterio.merge +
  clipping, nodata propagation; the result is written by
  `merge(dst_path=...)` — peak memory ~1.06x the raster size, A3-4;
  options `dst_kwds=`, `snap_to_source_grid=`, `assign_crs=`, `dtype=`,
  off by default — used by the PL cutout; a source off the majority
  grid = a warning in the log). `check_source_grid`, `has_valid_pixels`.
- **`kartograf.core.bbox`:** `BBox` (`kartograf.BBox`,
  `core.sheet_parser.BBox`, `core.geometry.BBox` are the same class),
  `validate_bbox`, `transform_bbox` (dense envelope: 21 points per
  edge, transformer cache, pinned operation via `transformer=` —
  duck typing), `is_czech_crs`; `transform/bbox.py::envelope_from_2180`
  for CORINE/SoilGrids (D19).
- **`kartograf/core/parser_registry.py`** — registry of sheet systems (literal
  `SYSTEMS`: pl2000, cz_tm33, cz_sm5, fallback pl1992; `detect_system`
  always returns `SheetSystem`); `SheetParser` and `FileStorage` delegate to
  the registry (identical results).
- **CLI split into modules** `cli/_parser.py`, `parse_cmd.py`,
  `download_cmd.py`, `landcover_cmd.py`, `soilgrids_cmd.py`, `cache_cmd.py`;
  `cli/commands.py` is a facade with the entry point `main` (unchanged).
- **`KARTOGRAF_DEBUG=1`** — full traceback instead of the shortened `Error: ...`
  for every exception reaching the `main` barrier (also
  `KartografError`; N1-1, N17).

### Changed

#### HTTP transport
- **One transport for all providers:** GUGiK files
  (NMT/NMPT/orto/LAZ/BDOT10k), CORINE, SoilGrids and CUZK are downloaded by
  `transport.http.download_to` with the hooks `validate=` (CORINE/SoilGrids:
  `reject_error_document` — a WMS/WCS XML/HTML report without retries) and `save=`
  (BDOT10k GPKG: ZIP extraction); queries (sheet index, WFS LAZ, TERYT
  BDOT10k, `CuzkClient.query`) use `get_with_retry` (optional `params=`).
  Replaces six copies of the download loop in the providers (D1).
- **Retry policy:** max 3 attempts (`MAX_RETRIES`, not configurable),
  only network errors, HTTP 429 and 5xx are retried; other 4xx (e.g. 404 for a
  wrong WCS coverage name) end immediately with the message `HTTP <code>
  (bez ponowien)`. The `Retry-After` header (seconds or HTTP date) extends
  the pause, max 60 s (`MAX_RETRY_AFTER`). A single backoff: 2 s, then 4 s
  (`backoff_delay`). `DownloadError.status_code` carries the HTTP code of the last
  attempt (previously `None`). Content errors (JSON, OGC report) are not retried.
  The TERYT BDOT10k query and the CUZK index are retried (previously a single attempt).
  New: `is_retryable`, `retry_wait`, `http_status`, `http_failure`
  (N5, N9).
- **Atomic write via `os.replace`** (also the BDOT10k GPKG merge) instead of
  `Path.rename` — on Windows `--force` over a downloaded sheet failed with
  `FileExistsError`. The target directory is created only after a successful HTTP
  response (a failed download does not leave an empty directory).
- **`DownloadError` messages in Polish** (`HTTP 404 (bez ponowien)`,
  `po 3 probach`); an NMT/NMPT/orthophoto file download error gives the file name
  from the URL, not the sheet code (`84183_1852496_N-34-139-C-a-3-1.asc (OpenData): HTTP
  404`).
- **Sessions:** one HTTP session per thread (`transport.http.SessionPerThread`,
  `make_gugik_session`: keep-alive, `User-Agent: kartograf/<version>`) in
  all GUGiK providers, BDOT10k, CORINE (also CLMS queries
  in direct mode) and SoilGrids — instead of a new, never-closed
  `requests.Session()` on every call; providers keep
  `self._sessions` (D2). Sheet index GetCapabilities/GetFeatureInfo queries
  use a per-thread session and retries (S1).

#### NMT PL and the GUGiK sheet index
- **Sheet index layers (NMT/NMPT/orthophoto) exclusively from GetCapabilities** —
  shared `skorowidz._fetch_wms_layers` with the provider's `LAYER_PATTERN` (orthophoto:
  `SkorowidzeOrtofotomapy<year>`/`Starsze`, without `Zasiegi` variants),
  yearly layers in descending order, aggregate and `Starsze` layers at the end, in-memory cache
  of successful responses only. No hardcoded lists and no fallback: a GetCapabilities
  failure = `DownloadError`. GetCapabilities uses the provider timeout
  (30 s NMT/NMPT, 60 s orthophoto or `timeout=` from `download()`) instead of the
  hardcoded 10 s (N3, E10).
- **Diagnosis of sheet index failures:** a failure of all layers = service
  unavailability, not "no coverage for the sheet code" (A2-9); a partial failure with the sheet missing
  in the remaining ones = "coverage uncertain" (`DownloadError`, code 1).
  A response that is an OGC exception report (`ServiceExceptionReport`,
  `ows:ExceptionReport`, e.g. `LayerNotDefined` with HTTP 200) or a broken
  GetFeatureInfo template is a failed layer query, not a missing sheet
  (previously they gave a false `NoCoverageError`, and in a cutout nodata that
  subsequent runs skipped); a URL in the response still wins, an HTML page
  without OGC markers (an empty MapServer template) means a missing sheet (I-2, N1).
- **`DownloadManager.download_sheet` returns (and describes with a sidecar) the path
  returned by the provider** — like `download_hierarchy`/`download_sheets`;
  previously the manager's target path. Sequential and parallel modes share
  one "download sheet" body (`_fetch_sheet`) and one progress report
  (`downloading` only sequentially) (D10).
- **Sheet code lists expanded into hierarchies** (`--bbox`/`--geometry`)
  are downloaded sequentially, with parallelism inside each hierarchy — the
  multiplication of threads disappears (previously up to `--workers`^2 tasks to GUGiK) (A2-3).
- **`DownloadManager` with a provider that knows its vertical CRS** does not log the correction
  "5m only EVRF2007" (the vertical CRS comes from the provider); the CLI with `--resolution 5m
  --vertical-crs KRON86` creates a provider corrected by
  `create_nmt_provider` (D11).

#### Metadata cache
- **File opened lazily:** `MetadataCache()` does not create
  `.kartograf_cache.db` on construction — the file and schema are created on the
  first write (`set_*`); reads with no file are a miss,
  `stats()` returns zeros (key `db_exists`), `clear()`/`vacuum()`/`close()`
  create nothing. `kartograf cache path|stats|clear` in a directory without a database do not
  create it (`Database size: - (file not created yet)`). Opening (WAL,
  tables, migration of an old database — removal of `url_cache`) happens under the existing
  lock.
- **A corrupted cache does not block downloads:** an SQLite error on open,
  read or write (garbage instead of a database, truncated database, no permissions,
  `database is locked`) disables the cache for the rest of the instance's life — reads
  are a miss, writes are a no-op, `stats()` returns zeros and the key `error`
  (`MetadataCache.error`); one warning per instance (`logger.warning`
  or `on_disabled=`), no exception, thread-safe. The download CLI prints
  ``Warning: cache metadanych nieczytelny (<path>): <error> — praca bez
  cache; uzyj `kartograf cache clear` albo usun plik`` (stderr, also
  with `-q`; exit code according to the download result), and when another process holds the lock
  `Warning: cache metadanych zablokowany przez inny proces (...)` without advice to
  delete. `kartograf cache clear` removes the unreadable file with `-wal`/`-shm`
  (`Usunieto nieczytelny plik cache: <path>`, code 0; no permission or
  lock = `Error:`, code 1), `cache stats` prints ``Error: cache
  nieczytelny: <path> (<error>) — uzyj `kartograf cache clear` `` (code 1),
  `cache path` unchanged. Previously a sheet list ended with the failure of
  EVERY sheet (`file is not a database`, code 1).

#### Land cover, HSG, BDOT10k
- **The land cover output directory is created only when the file is written**
  (`download_to` after a successful response): `LandCoverManager()` and `kartograf
  landcover list-layers` leave no directories; BDOT10k, CORINE
  and SoilGrids do not create it before the query (a failed download, e.g.
  HTTP 404, does not leave an empty directory).
- **HSG: output directory only on write** — `kartograf soilgrids
  hsg` and `HSGCalculator.calculate_hsg_by_bbox`/`_by_godlo` create the directory
  right before writing the raster (a missing `--geometry` file or a SoilGrids error
  does not leave an empty `./data/hsg`).
- **`Bdot10kProvider.DEFAULT_TIMEOUT` = 120 s** as the default value of
  `download_by_admin_unit/godlo/bbox` (TERYT query 30 s) (N11).
- **BDOT10k GPKG assembled in a local temporary directory** and moved
  to the target by a copy alongside + `os.replace` (SMB/CIFS network shares without byte-range
  locks ended SQLite with `database is locked`); cleanup also on
  exception.
- **CORINE and SoilGrids:** bbox envelope from EPSG:2180 via
  `envelope_from_2180` (result unchanged, D19).

#### CLI
- **`Downloading <sheet_code> ...`** is printed only at the start of the download
  (`download_sheet(on_download=)`), not for `Skipped`/`Error:`;
  a single sheet code skipped as existing prints `Skipped <sheet_code> -
  already exists at ...` instead of `Downloaded to` (decided by
  `manager.last_sheet.skipped`); `Error:` is not preceded by an empty line when the progress
  bar did not start.
- **`--help` texts** describe CZ/CUZK, SW layers in BDOT10k, SoilGrids, LAZ,
  HSG, `sheet_cache`, campaigns; `--scale` in Polish with a reference to
  [`docs/USAGE.md` 1.6](USAGE.md#16-when---scale-is-required), `--resolution` describes SM5 (5m only) vs TM33/bbox
  (2m default or 5m) (A6-13).
- Internally: one transformation error helper (`Error: ... Remedium:
  ...`, `_print_transform_error`, D6) and one sheet list header
  (`_print_sheet_list`, D15); message content unchanged.

#### Package and dependencies
- **`pyproject.toml`:** dynamic version from `kartograf.__version__`
  (the `0.6.1` vs `0.7.0-dev` mismatch removed; `dynamic = ["version"]`);
  `[tool.setuptools.packages.find] include = ["kartograf*"]` (`tests/` outside the
  distribution); description and keywords about CUZK/DMR/LAZ (A6-4, A6-5, A6-6).
- **Licence as an SPDX expression (PEP 639):** `license = "MIT"` +
  `license-files = ["LICENSE"]`, no licence classifier, real
  `authors`; build-system `setuptools>=77.0.3` (without `wheel`) — a build without
  isolation requires setuptools >= 77, distributions have `Metadata-Version:
  2.4` with `License-Expression: MIT` and LICENSE in `dist-info/licenses/`,
  upload to PyPI requires twine >= 6.x.
- **Source package (sdist) with complete tests:** `MANIFEST.in`
  (`graft tests`) adds `tests/conftest.py`, `tests/__init__.py`
  and `tests/fixtures/` — offline tests pass from an unpacked sdist
  (the wheel still has no `tests/`). Classifier `Programming Language :: Python
  :: 3.13`.

#### Code quality and gate
- **Gate:** offline tests (`pytest tests/ -m "not live"`), coverage threshold
  `fail_under` in `pyproject.toml`, `ruff check .` and `ruff format --check .`
  on the whole repo, `mypy kartograf/ tests/`
  without errors. `.claude/` in `.gitignore` and outside ruff/mypy. `live` tests
  require a network and are not part of the gate (`pytest -m live`, only deliberately).
- **mypy without errors:** typing-only fixes, without `# type:
  ignore`/`cast`; visible effect: a missing `private_key` in the CLMS
  credentials ends with an explicit message (proxy: `None` + log, direct
  mode: `DownloadError`) instead of an error from PyJWT. `affine` in
  `ignore_missing_imports`. Removed `from __future__ import annotations`
  (Python 3.12; forward references in `core/sheet_parser.py` in quotes).
- **Offline tests:** `tests/conftest.py` fails every test that opens a
  non-loopback socket (exception: the `live` marker) and stubs the sheet index
  GetCapabilities; layer discovery tests disable the stub with the marker
  `real_wms_layers`. Fixtures from raw server responses
  (`tests/fixtures/gugik_skorowidz/`, `gugik_laz/`, `gugik_asc/`, `cuzk/`).
  Fixes have pinning tests (RED before the fix, GREEN after); `live`
  WMS PL-2000 tests check real records/CRS (N5).
- **PL cutout verified offline on real 5 m sheets:** target
  EPSG:2180 with no value discrepancies relative to the sheet containing the pixel
  centre; target EPSG:5514 consistent with an independent GDAL warp of each sheet
  (deviations at seams — [`docs/ARCHITECTURE.md` 4.3](ARCHITECTURE.md#43-pl-bbox--geometry-with---cutout-adr-035-adr-038-adr-042-d14)).
- **Internal deduplication** (no behaviour change): `GugikWcsMixin`
  (`providers/pl/wcs.py`: `WCS_FORMATS`, `_construct_wcs_url`,
  `get_supported_formats` for NMT/NMPT and orthophoto), `validate_godlo`
  in `SkorowidzLayersMixin`, `skorowidz.coverage_hints`, shared
  `warp_to_grid` in the CZ path (D8, D13, D14). Removed the unreachable branch
  `--product laz` in area dispatch and the dead fallbacks
  `getattr(args, "vertical_crs", "KRON86")` (N5-1).

#### Documentation
- New [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) (architecture, data contracts, `data/`
  layout) and [`docs/USAGE.md`](USAGE.md) (guide: CLI and library examples, download
  result, campaigns, CLMS, known problems; 1.6 "Kiedy `--scale` jest
  niezbedne": target scale = GUGiK sheet scale, PL-1992 without the flag,
  PL-2000 usually `--scale 1:2000`). Examples without the unnecessary `--scale
  1:10000` for a PL-1992 sheet code, `kartograf download CTES96` without
  `--resolution`.
- `docs/DEVELOPMENT_STANDARDS.md` (15-17) is the main source of conventions
  (`IMPLEMENTATION_PROMPT.md` removed); `README.md` shortened to an
  introduction; `CLAUDE.md` limited to critical rules and pointers;
  ADR index solely in [`docs/DECISIONS.md`](DECISIONS.md) (erratum 1 to [ADR-009](DECISIONS.md#adr-009-expanding-development_standards-and-implementation_prompt)).
- Documentation consistent with behaviour: retries only for network/429/5xx,
  a sheet across the border in list mode = `Warning:` and code 0, list of timeouts,
  the `cli -> transport` edge in [ARCHITECTURE 2](ARCHITECTURE.md#2-layers-and-module-dependencies), docstrings of
  `LandCoverManager`/`MetadataCache`/`download_pl_cutout` (N2, N4, N10,
  N13, N16). Live verification of CZ stage 1, border areas and the maritime strip, edge
  cases and [ADR-030](DECISIONS.md#adr-030-campaign-strategies-newestall---min-year-and-the-kampanie-layout-with-a-hard-link) campaigns.

### Removed

#### Library API, CLI and providers
- Dead CLMS/Keychain code in `providers/corine.py` (`KEYCHAIN_SERVICE`,
  `get_credentials_from_keychain`, `save_credentials_to_keychain`,
  `get_clms_credentials`) — credentials are read only by the auth
  proxy subprocess; `CorineProvider.DLR_YEARS` (A5-1).
- Hardcoded `WMS_LAYERS` and the fallback to them (also obsolete NMPT layers)
  — layers come from GetCapabilities; `GugikProvider.FORMAT_EXTENSIONS`
  and the override of `get_file_extension`, `GugikOrtoProvider.OPENDATA_URL_PATTERN`,
  the providers' `RETRY_BACKOFF_BASE` attributes, `SoilGridsProvider.TERYT_WMS_ENDPOINT`
  (table in BREAKING).
- `MetadataCache.get_url/set_url` and the `url_cache` table (removed when
  the database is opened).
- The `/token` endpoint of the auth proxy and `AuthProxyClient.get_access_token()`.
- The `GML` format (A6-2).
- Re-exports of command implementations from the `cli/commands.py` facade (BREAKING).
- The module `kartograf.providers.landcover_base` (classes in
  `kartograf.providers.base`) and old provider modules outside
  `providers/pl/`.
- Private `core.geometry._transform_bbox` (4 corners) — replaced by
  `core.bbox.transform_bbox` (K6).

#### Package and documentation
- `requirements.txt` and `requirements-dev.txt` — the only source of dependencies
  is `pyproject.toml`.
- `IMPLEMENTATION_PROMPT.md` (content in `docs/DEVELOPMENT_STANDARDS.md`).

### Fixed

#### Parsers and sheet selection
- **Sheet selection from an envelope across systems:** `SheetParser.get_bbox`,
  `Parser2000.get_bbox`, PL-1992/PL-2000 selection and the SHP/GPKG readers
  (`read_feature_bboxes`/`get_overall_bbox`/`find_sheets_for_geometry`)
  compute envelopes with one function, `core.bbox.transform_bbox` (21 points per
  edge) instead of 4 corners: an EPSG:2180 bbox across the 19°E meridian
  no longer loses the strip at the upper edge (for a 20 km bbox 6 sheets were omitted; at the
  cost of possible redundant sheets), coarse sheets across 19°E (e.g.
  `N-34`) have a correct lower edge (-468 m), an SHP/GPKG feature across 19°E
  no longer loses ~65 m in the north, `find_sheets_for_bbox(..., system="2000")`
  from a WGS84 bbox across the zone's central meridian (15/18/21/24°E) no longer loses a
  row of sheets (e.g. 16 instead of 8). 1:10000 sheets unchanged (1e-6 m).
  The same applies to the PL cutout and LAZ tile selection from a WGS84 bbox (the cutout's `min_y`
  lower by ~479 m) and to country detection under `auto`.
- **Performance:** `SheetParser.get_bbox("EPSG:2180")` builds the transformer once
  per process (200 calls: 1371 ms -> 8 ms); SHP/GPKG readers — one
  transformer per layer.
- **Whitespace around the sheet code:** `detect_system`, `path_parts`,
  `SheetIndex.sm5_sheet` and `CuzkDmrProvider.download` trim it consistently
  with the parsers; the CLI trims the positional sheet code of `download`/`parse` (`kartograf
  download " 302_5550"` no longer goes down the PL path with the misleading `Nieprawidlowe godlo
  PL-1992`).
- **`kartograf parse 6`:** a bare PL-2000 zone number (5-8) gives a notice that it
  is a zone, with the coarsest format `strefa.pas.slup` (e.g. `6.179.12`),
  also with an explicit `uklad=` in `SheetParser`; the generic sheet code error lists the formats
  of PL-1992 and PL-2000 with examples.
- **`--geometry`:** point SHP files give a degenerate bbox instead of
  `AttributeError`; GPKG without an envelope in the header reads the point from WKB (also
  Z/M and EWKB with the SRID flag), an empty geometry is skipped, an unsupported type =
  `ValidationError` instead of silently skipping the record (A1-3, A1-5).

#### CLI
- **bbox validation in the CLI:** `kartograf download --bbox` (PL, CZ, LAZ),
  `landcover download --bbox` and `soilgrids hsg --bbox` parse the bbox with a single
  `cli._parser.parse_bbox_arg` — a reversed bbox, NaN/inf or a wrong count
  of values = `Error: Invalid bbox format: <reason>. Expected: ...` on stderr
  and exit code 1 (previously a junk sheet, a download or `Error: ValueError`;
  the hint does not go to stdout) (K7b).
- **`kartograf landcover download`** with an invalid `--property`/`--depth`/
  `--stat` (SoilGrids) or `--year` (CORINE) ends with `Error: <content>`
  and exit code 1 before any network access, without `ValueError:` and the `KARTOGRAF_DEBUG` hint
  (N8).
- **`main()` has an exception barrier:** an error other than `KartografError` =
  `Error: <Type>: <message>` with the `KARTOGRAF_DEBUG=1` hint and exit code 1
  instead of a traceback (N1-1).

#### NMT PL and the GUGiK sheet index
- **The sheet index record parser** recognises `.ASC` URLs regardless of
  letter case (H1).
- **Outdated sheet index layer names** (NMT 1m/EVRF2007, orthophoto) — the hardcoded
  lists from 0.6.1 contained retired layers (e.g. `SkorowidzeNMT2023`; yearly
  orthophoto layers 2018..2023 merged into `SkorowidzeOrtofotomapyStarsze`), did not
  know the new vintages (2026), and the orthophoto got "Invalid layer(s) given
  in the LAYERS parameter"; the cause is removed (layers from GetCapabilities).

#### Cache and storage
- **`MetadataCache`:** reads under the same lock as writes (parallel
  reads could return a row of a different key, A2-1); `__del__` does not
  import and does not raise when the interpreter shuts down (`ImportError:
  sys.meta_path is None`).
- **`FileStorage.delete()`** also removes the `.meta.json` sidecar.

#### Land cover, HSG, CORINE, auth proxy
- **`Bdot10kProvider`** returns the path of the `.gpkg` file actually written
  (the sidecar no longer lands next to a non-existent file, A2-6).
- **`CLMS_CREDENTIALS` is read:** the variable is passed to the auth
  proxy subprocess (before Keychain), so CORINE GeoTIFF works also on Linux
  and Windows — previously the only source was the macOS Keychain (A4-1).
- **Auth proxy and client:** a truncated stream no longer appends a 502 response to
  the raster body (a download without `Content-Length` is framed as chunked),
  `download_file()` writes through a temporary file and checks
  `Content-Length` (was: `True` and a corrupted GeoTIFF, A4-2); proxy start
  and singleton under a lock, the subprocess handle and the stderr-draining thread as
  class state (two threads do not start two proxies, parallel CORINE does not
  mix GeoTIFF with PNG); after `kill()` the subprocess is reaped (`wait`, no
  zombie), the streamed `/download` response is closed; missing credentials
  do not start the subprocess (`AuthProxyClient.is_available()` = False outside
  macOS), port reading with a timeout, stderr drained (N4-1, A4-11, A4-13,
  A4-14).
- **SoilGrids and CORINE:** the bbox envelope via `transform_bounds()` instead of
  two corners (the requested area was ~10% too narrow); CORINE computes the
  WMS image aspect ratio from the metric envelope (the DLR 1990 branch lost 1.7x
  of vertical resolution) (A4-7).
- **HSG:** nodata pixels (`-32768`, `NaN`, the raster's nodata value) get
  0 ("brak danych"), not group B (A4-5); `soilgrids hsg --stats` computes
  area geodetically for EPSG:4326 rasters (was `0.00 ha`, A4-6).

## [0.6.1] - 2026-03-24

### Fixed
- **NMT 5m: fixed WMS layer names**
  - `WMS_LAYERS["5m"]["EVRF2007"]`: `SkorowidzeNMT2022` → `SkorowidzeNMT2022iStarsze`
  - Removed the non-existent layer `SkorowidzeNMT2021iStarsze`
  - Added the missing layer `SkorowidzeNMT2025`
  - The wrong names caused no results when downloading NMT 5m despite the data being available

### Added
- **WMS layer validation via GetCapabilities**
  - `_fetch_wms_layers()` — fetches the list of available layers from WMS GetCapabilities
  - `_get_validated_layers()` — compares hardcoded layers with the live WMS, auto-updates on mismatch
  - Lazy validation: only on the first call of `_get_opendata_url()`
  - Graceful fallback: if GetCapabilities is unavailable, uses the hardcoded layers
  - Warning logged when a mismatch between hardcoded and live is detected
  - In-memory cache per provider instance (no lock, benign duplicate OK)
  - Separate 10s timeout for GetCapabilities
  - Works for GugikProvider (NMT) and GugikNmptProvider (NMPT) through inheritance
  - GugikOrtoProvider not supported (different inheritance hierarchy)

### Tests
- **1007 tests** (+17 new)
  - New `tests/test_wms_layer_validation.py` — 17 tests for WMS layer validation

---

## [0.6.0] - 2026-03-03

### Added
- **Parallel downloads with ThreadPoolExecutor**
  - `DownloadManager(max_workers=4)` — configurable thread pool for hierarchy downloads
  - `DownloadResult` dataclass — structured results with succeeded/failed/skipped tracking
  - `_download_hierarchy_parallel()` — concurrent sheet downloads with progress callbacks
  - `LandCoverManager.download_batch()` — parallel batch download for land cover data
  - CLI: `--workers`/`-w` flag on `kartograf download` (default: 4)
  - Thread-safe temp filenames in all providers (`pid_threadid.tmp` pattern)
- **SQLite metadata cache (MetadataCache)**
  - `kartograf/cache/metadata.py` — SQLite WAL mode, TTL 7 days, thread-safe writes
  - URL cache for GUGiK OpenData lookups (NMT, NMPT, Orto)
  - TERYT cache for BDOT10k point-to-TERYT resolution
  - `prune_expired()` — automatic cleanup of stale entries
  - Integrated with GugikProvider, GugikNmptProvider, GugikOrtoProvider, Bdot10kProvider
  - CLI: `kartograf cache stats|clear|path`
- **PL-2000 BBox verification tests**
  - 67 new tests: reference values, hierarchy consistency, live WMS, edge cases
  - `@pytest.mark.live` marker for GUGiK WMS integration tests
- **Public API: export of MetadataCache and DownloadResult**
  - `from kartograf import MetadataCache, DownloadResult`

### Tests
- **990 tests** (+155 new)

---

## [0.5.0] - 2026-03-02

### Added
- **PL-2000 sheet naming system — full support**
  - `Parser2000` class for parsing PL-2000 sheet codes (format `zone.row.column[.subdivisions]`)
  - 5 scales: 1:10000, 1:5000, 1:2000, 1:1000, 1:500
  - 4 meridian zones: 5 (EPSG:2176), 6 (EPSG:2177), 7 (EPSG:2178), 8 (EPSG:2179)
  - BBox calculation with CRS transformation (pyproj)
  - Hierarchy: get_parent(), get_children(), get_all_descendants(), get_hierarchy_up()
  - `find_sheets_2000_for_bbox()` — BBox to PL-2000 sheet code lookup
- **SheetParser auto-detection of PL-1992 vs PL-2000**
  - `SheetParser("6.179.12")` automatically recognises PL-2000
  - `SheetParser("N-34-130-D")` automatically recognises PL-1992
  - Validation of system/format consistency
- **find_sheets_for_bbox: parameter system="1992"|"2000"**
  - `find_sheets_for_bbox(bbox, system="2000")` returns PL-2000 sheet codes
  - `find_sheets_for_geometry()` also supports the system parameter
- **CLI: full PL-2000 support**
  - `kartograf parse 6.179.12.20` — auto-detection, displays the zone and CRS
  - `kartograf download --bbox ... --system 2000` — download with PL-2000 sheet codes
  - `--bbox-crs` extended to EPSG:2176-2179
- **FileStorage: support for PL-2000 paths**
  - Directory layout: `nmt_2000_1m/6/179/12/20/6.179.12.20.asc`
    (note 2026-08-22: the `nmt_2000_1m` subdirectory was not implemented —
    PL-2000 sheets landed in `nmt_<res>/` next to PL-1992, see [ADR-017](DECISIONS.md#adr-017-pl-2000-sheet-naming--composition-pattern-with-auto-detection)
    and the `FileStorage` docstring; separating the directories was postponed.
    **Completed in 0.7.0** — [ADR-026](DECISIONS.md#adr-026-data-layout-per-product--segments-and-templates-in-descriptors) gave PL-2000 its own segments
    `nmt/pl_2000_<res>_<vcrs>/`; see Breaking Changes 0.7.0)
- **Public API: export of Parser2000 and find_sheets_2000_for_bbox**
  - `from kartograf import Parser2000, find_sheets_2000_for_bbox`

### Removed
- **BDOT10k: removed filtering by category (--category pt/hydro)**
  - The whole BDOT10k file is downloaded without splitting into categories
  - Removed the constants `PT_LAYERS`, `HYDRO_LAYERS`, `CATEGORY_FILTERS`
  - Removed the `category` parameter from `download_by_teryt()`, `_download_with_retry()`, `_extract_gpkg_from_zip()`
  - Removed the CLI argument `--category`
  - `_extract_gpkg_from_zip()` extracts and merges all GPKG layers from the ZIP
  - `get_available_layers()` returns all 15 layers (PT* + SW*)

### Fixed
- **download_sheet(): PL-2000 sub-10k sheet codes downloaded directly**
  - PL-2000 sheet codes at scales 1:5000, 1:2000, 1:1000, 1:500 are now downloaded
    as single files, without attempting to expand to 1:10000
- **CLI: dynamic scale labels**
  - `format_hierarchy()` — header "from current to X" instead of hardcoded "1:1000000"
  - `format_children()` — "finest scale X" instead of hardcoded "1:10000"

### Tests
- **835 tests** (+199 new; 849 during development — 14 `--category`
  tests were removed in the same version together with the flag, [ADR-016](DECISIONS.md#adr-016-bdot10k--removing-category-filtering-downloading-the-whole-file))

---

## [0.4.1] - 2026-02-08

### Fixed
- **BDOT10k: rtree spatial indices preserved during GPKG merge**
  - After merging multiple GPKG files, only the base (first) file kept its rtree index
  - New `_copy_rtree_index()` method copies rtree virtual table, data, and `gpkg_extensions` entry
  - All merged layers now retain spatial indices for fast spatial queries

### Added
- **Geometry file selection (`--geometry FILE`)**
  - Support for SHP (via pyshp) and GPKG (via sqlite3 + envelope parsing) input files
  - Per-feature bbox extraction for precise tile selection (not entire file bbox)
  - `find_sheets_for_geometry()` — public API for geometry → sheet code lookup
  - `get_overall_bbox()` — union bbox for landcover/soilgrids
  - CRS auto-detection from .prj (SHP) and gpkg_spatial_ref_sys (GPKG)
  - New dependency: `pyshp>=2.3.0`
- **CLI: `--geometry` and `--layer` for all download commands**
  - `kartograf download --geometry area.shp` — NMT tiles intersecting features
  - `kartograf download --geometry area.gpkg --layer catchments` — GPKG layer selection
  - `kartograf landcover download --source bdot10k --geometry area.shp`
  - `kartograf soilgrids hsg --geometry area.shp`

### Tests
- **636 tests** (+62 new)
  - 31 tests in `test_geometry.py`: envelope parsing, SHP/GPKG reading, CRS transform, find_sheets_for_geometry, get_overall_bbox
  - 12 CLI geometry tests: download/landcover/soilgrids --geometry, mutual exclusivity
  - 5 tests in `TestBdot10kRtreeIndex`: merge preserves indices, no geometry, no index, extensions copied, base preserved

---

## [0.4.0] - 2026-02-07

### Added
- **NMPT (digital surface model)**
  - `GugikNmptProvider` — inherits from GugikProvider, overrides the NMPT endpoints
  - Only 1m resolution, vertical CRS: KRON86 or EVRF2007
  - Download: sheet code → OpenData ASC, bbox → WCS GeoTIFF
- **Orthophoto (Standard Resolution, 25cm)**
  - `GugikOrtoProvider` — a separate class, TIF format
  - No vertical CRS (2D RGB), 9 WMS layers (2018-2025+older)
  - Download: sheet code → OpenData TIF, bbox → WCS GeoTIFF
- **CLI `--product {nmt,nmpt,orto}` — product selection in the download command**
  - `kartograf download N-34-130-D-d-2-4 --product nmpt` — downloads NMPT
  - `kartograf download --bbox ... --product orto` — downloads an orthophoto
  - Default: nmt (unchanged)
- **`find_sheets_for_bbox()` — reverse lookup: bbox → sheet codes**
  - Hierarchical clipping algorithm (mathematical, no WFS)
  - Supports EPSG:2180 and EPSG:4326
  - Any target scale (1:1M to 1:10k)
  - Optimised 1:200k search (12x12 grid)
- **CLI `kartograf download --bbox` — downloading NMT for a bbox**
  - `--bbox min_x,min_y,max_x,max_y` — bbox coordinates
  - `--bbox-crs {EPSG:2180,EPSG:4326}` — bbox CRS (default EPSG:2180)
  - `godlo` becomes optional (godlo XOR --bbox)
  - Automatic sheet detection and downloading in a loop
- **Automatic expansion of sheet codes to 1:10000 in `download_sheet()`**
  - `download_sheet("N-34-130-D-d-2")` (1:25000) → automatically downloads 4 sheets of 1:10000
  - `download_sheet("N-34-130-D-d")` (1:50000) → downloads 16 sheets of 1:10000
  - For 1:10000 sheet codes the behaviour is unchanged (a single file)
  - New parameter `on_progress` — progress callback when expanding the hierarchy
  - Return type: `Path` (1:10000) or `list[Path]` (coarser scales)
  - CLI adapted — displays the number of downloaded files when expanding

### Tests
- **574 tests, coverage 83.95% (target of 80% reached)**
  - New `tests/test_gugik_nmpt.py` — 21 tests for GugikNmptProvider
  - New `tests/test_gugik_orto.py` — 25 tests for GugikOrtoProvider
  - New `tests/test_auth_client.py` — 30 tests for AuthProxyClient
  - New `tests/test_auth_proxy.py` — 24 tests for CLMSCredentials, ProxyHandler
  - Extended `tests/test_cli.py` — +12 tests (product CLI), +11 tests (landcover/soilgrids CLI)
  - Extended `tests/test_storage.py` — +8 tests (product storage)
  - Extended `tests/test_download_manager.py` — +3 tests (default_ext)
  - Extended `tests/test_landcover.py` — +38 tests
  - Extended `tests/test_hsg.py` — +6 tests

### Fixed
- Improved the error message when there is no NMT 5m coverage — instead of the technical "No ASC file found in any WMS layer" it shows a readable notice that GUGiK has no coverage for the given area

### Changed
- **FileStorage: subdirectories `1m`/`5m` → `nmt_1m`/`nmt_5m`**
  - New `product` parameter in FileStorage (e.g. product="nmpt", product="orto")
  - Structure: `data/nmt_1m/...`, `data/nmt_5m/...`, `data/nmpt/...`, `data/orto/...`
- **DownloadManager: dynamic file extension**
  - `_default_ext` is taken from `provider.default_extension` instead of hardcoded `.asc`
- **BaseProvider: new property `default_extension`** (default `.asc`)
- Migration from black + flake8 to ruff (pyproject.toml)
- Removal of .flake8, addition of .editorconfig
- Standardisation of documentation according to shared/standards
- Rewrite of CLAUDE.md (7 sections, approx. 148 lines)
- Rewrite of the progress note (4 sections, condensed from 785 lines)
- Expansion of DEVELOPMENT_STANDARDS.md (722 lines, 15 sections according to shared/standards)
- Expansion of IMPLEMENTATION_PROMPT.md (284 lines, 11 sections, current v0.3.2 context)
- Update of README.md, [PRD.md](PRD.md), [SCOPE.md](SCOPE.md)
- Automatic code fixes by `ruff check --fix` (63 fixes: imports, type annotations)

### Added
- ruff configuration (linter + formatter) in pyproject.toml
- File .editorconfig
- Section [project.optional-dependencies] dev in pyproject.toml
- [docs/DECISIONS.md](DECISIONS.md) — register of 9 architectural decisions (ADR)

### Removed
- File .flake8 (configuration covered by ruff)
- Section [tool.black] from pyproject.toml

---

## [0.3.2] - 2026-01-21

### Changed - Storage Structure and Default Vertical CRS

- **Default vertical CRS changed to EVRF2007**
  - `GugikProvider`: default `vertical_crs` changed from `"KRON86"` to `"EVRF2007"`
  - `DownloadManager`: default `vertical_crs` changed from `"KRON86"` to `"EVRF2007"`
  - CLI: `--vertical-crs` defaults to `EVRF2007`
  - Kronstadt 86 (KRON86) is obsolete and available as a legacy option

- **New directory layout with resolution**
  - `FileStorage`: new `resolution` parameter (default `"1m"`)
  - NMT files are now separated by resolution:
    ```
    data/1m/N-34/130/D/d/2/4/N-34-130-D-d-2-4.asc   # for 1m
    data/5m/N-34/130/D/d/2/4/N-34-130-D-d-2-4.asc   # for 5m
    ```
  - `DownloadManager` automatically passes `resolution` to `FileStorage`
  - Default file extension changed from `.tif` to `.asc`

### Breaking Changes

- **Directory layout** - NMT files are now saved in the `1m/` or `5m/` subdirectory
  - Old path: `data/N-34/130/D/d/2/4/N-34-130-D-d-2-4.asc`
  - New path: `data/1m/N-34/130/D/d/2/4/N-34-130-D-d-2-4.asc`

- **Default vertical_crs** - changed from `KRON86` to `EVRF2007`
  - To use the old CRS: `--vertical-crs KRON86`

**Usage examples:**
```bash
# Download NMT 1m (EVRF2007 by default)
kartograf download N-34-130-D-d-2-4
# → data/1m/N-34/130/D/d/2/4/N-34-130-D-d-2-4.asc

# Download NMT 5m
kartograf download N-34-130-D-d-2-4 --resolution 5m
# → data/5m/N-34/130/D/d/2/4/N-34-130-D-d-2-4.asc

# Use the old Kronstadt (legacy) vertical CRS
kartograf download N-34-130-D-d-2-4 --vertical-crs KRON86
```

---

## [0.3.1] - 2026-01-21

### Added - NMT Resolution Selection

- **NMT resolution selection** - Support for NMT data in two resolutions
  - `1m` (GRID1) - high resolution, default
  - `5m` (GRID5) - lower resolution, EVRF2007 only

- **GugikProvider** - New `resolution` parameter
  - `GugikProvider(resolution="5m", vertical_crs="EVRF2007")`
  - New WMS endpoints for 5m: `SheetsGrid5mEVRF2007`
  - Automatic validation: 5m requires EVRF2007
  - New methods: `get_supported_resolutions()`, `is_wcs_available()`
  - `download_bbox()` raises ValueError for 5m (WCS unavailable)

- **DownloadManager** - New `resolution` parameter
  - `DownloadManager(resolution="5m")` - automatically forces EVRF2007

- **CLI** - New option `--resolution`
  - `kartograf download N-34-130-D --resolution 5m`
  - Shortcut: `-r 5m`

**5m limitations:**
- Available only in the EVRF2007 vertical CRS
- No WCS support (download_bbox) - OpenData sheets only

**Usage examples:**
```bash
# Download NMT 1m (default)
kartograf download N-34-130-D-d-2-4

# Download NMT 5m
kartograf download N-34-130-D-d-2-4 --resolution 5m

# Download the hierarchy at 5m
kartograf download N-34-130-D --scale 1:10000 -r 5m
```

### Changed

- **Tests** - 365 tests (18 new for resolution)

### Fixed - Cross-Project Compatibility (2026-01-21)

- **Public API exports** - Added missing exports in the main module
  - Added `SoilGridsProvider` to `kartograf/__init__.py`
  - Added `HSGCalculator` to `kartograf/__init__.py`
  - It is now possible to import: `from kartograf import SoilGridsProvider, HSGCalculator`

### Fixed - QA Review (2026-01-21)

- **Version synchronisation** - Unified the version across all files
  - `pyproject.toml`: 0.3.0 → 0.3.1
  - `kartograf/__init__.py`: 0.3.0-dev → 0.3.1
  - `README.md`: updated status and test count

- **Dependency synchronisation** - Added missing dependencies
  - `pyproject.toml`: added `rasterio>=1.3.0`, `numpy>=1.24.0`
  - `requirements.txt`: added `PyJWT[crypto]>=2.8.0`

- **Tests** - Fixed the version test in `test_integration.py`

- **Documentation** - Added a QA Review section to the progress note

---

## [0.3.0] - 2026-01-18

### Added - SoilGrids and Hydrologic Soil Groups (HSG)

- **SoilGridsProvider** - Provider for ISRIC SoilGrids (soil data)
  - Global soil data at 250m resolution
  - WCS Endpoint: `https://maps.isric.org/mapserv`
  - **11 soil parameters:**
    - `bdod` - Bulk density (kg/dm³)
    - `cec` - Cation exchange capacity (cmol/kg)
    - `cfvo` - Coarse fragments (%)
    - `clay` - Clay content (%)
    - `nitrogen` - Total nitrogen (g/kg)
    - `ocd` - Organic carbon density (kg/m³)
    - `ocs` - Organic carbon stock (t/ha)
    - `phh2o` - pH in H2O
    - `sand` - Sand content (%)
    - `silt` - Silt content (%)
    - `soc` - Organic carbon (g/kg)
  - **6 depths:** 0-5cm, 5-15cm, 15-30cm, 30-60cm, 60-100cm, 100-200cm
  - **5 statistics:** mean, Q0.05, Q0.5, Q0.95, uncertainty
  - CRS transformation: EPSG:2180 → WGS84

- **HSGCalculator** - Hydrologic Soil Groups calculation for the SCS-CN method
  - `kartograf/hydrology/hsg.py` - hydrology module
  - Soil texture classification according to the USDA triangle (12 classes)
  - Mapping of texture to HSG (A, B, C, D)
  - **Hydrologic groups:**
    - A - high infiltration (sand, loamy sand)
    - B - moderate infiltration (sandy loam, loam)
    - C - slow infiltration (clay loam)
    - D - very slow infiltration (clay)
  - Automatic download of clay/sand/silt from SoilGrids
  - Coverage statistics for each HSG group

- **CLI soilgrids** - New CLI commands
  - `kartograf landcover download --source soilgrids --property <param> --depth <depth>`
  - `kartograf landcover list-layers --source soilgrids`
  - `kartograf soilgrids hsg --godlo <sheet_code>` - HSG calculation
  - HSG options: `--depth`, `--output`, `--keep-intermediate`, `--stats`

**Usage examples:**
```bash
# Download organic carbon
kartograf landcover download --source soilgrids --godlo N-34-130-D --property soc

# Download clay content
kartograf landcover download --source soilgrids --godlo N-34-130-D --property clay --depth 15-30cm

# Calculate HSG for the SCS-CN method
kartograf soilgrids hsg --godlo N-34-130-D --stats
```

### Added - Land Cover

- **LandCoverProvider** - New abstraction for land cover data providers
  - Methods: `download_by_teryt()`, `download_by_bbox()`, `download_by_godlo()`
  - Common interface for different data sources

- **Bdot10kProvider** - Provider for BDOT10k (GUGiK)
  - Downloading county packages by TERYT
  - Downloading via WMS GetFeatureInfo for the package URL
  - Downloading by sheet code (converted to bbox)
  - **12 land cover layers (PT*):**
    - PTGN - Unused land
    - PTKM - Transport areas
    - PTLZ - Forest areas
    - PTNZ - Undeveloped areas
    - PTPL - Squares
    - PTRK - Shrub vegetation
    - PTSO - Storage sites
    - PTTR - Agricultural areas
    - PTUT - Permanent crops
    - PTWP - Surface waters
    - PTWZ - Wetland areas
    - PTZB - Built-up areas
  - Automatic merging of PT* layers from ZIP into one GeoPackage
  - Output format: GeoPackage (.gpkg), SHP

- **CorineProvider** - Provider for CORINE Land Cover (Copernicus)
  - European land cover classification (44 classes)
  - Available years: 1990, 2000, 2006, 2012, 2018
  - **Three data sources (in priority order):**
    1. **CLMS API** - GeoTIFF with class codes (requires OAuth2)
    2. **EEA Discomap WMS** - PNG preview (years 2000-2018)
    3. **DLR WMS** - Fallback for 1990
  - OAuth2 RSA authentication for the CLMS API
  - Storing credentials in the macOS Keychain (service: `clms-token`)

- **LandCoverManager** - Management of land cover data downloads
  - Dispatch to the appropriate provider
  - Support for multiple area selection methods

- **CLI landcover** - New CLI commands
  - `kartograf landcover download --source bdot10k --teryt <code>`
  - `kartograf landcover download --source corine --year <year> --godlo <sheet_code>`
  - `kartograf landcover list-sources`
  - `kartograf landcover list-layers --source bdot10k`

### CLMS API Authentication - Auth Proxy

CorineProvider uses an **Auth Proxy** for secure CLMS API authentication:

**Security architecture:**
```
CorineProvider → localhost HTTP → AuthProxy (subprocess) → Keychain → CLMS API
```

- Credentials (RSA private key) are isolated in a separate process
- The main application never sees the credentials
- Only API responses are passed to the application

**New modules:**
- `kartograf/auth/proxy.py` - HTTP server isolating credentials
- `kartograf/auth/client.py` - client that starts the proxy automatically

**Configuration:**
1. Register at https://land.copernicus.eu
2. Generate API credentials (JSON)
3. Save to the Keychain:
   ```bash
   security add-generic-password -a "$USER" -s "clms-token" -w '<json_credentials>'
   ```

**Operating modes:**
```python
# Default (safe) - uses proxy
provider = CorineProvider()

# Direct (for testing) - credentials visible
provider = CorineProvider(clms_credentials={...}, use_proxy=False)
```

**Note:** If credentials are not configured, CorineProvider automatically uses WMS (PNG preview instead of GeoTIFF with class codes).

### Dependencies

- Added `PyJWT[crypto]>=2.8.0` - JWT generation for OAuth2
- Added `rasterio>=1.3.0` - GeoTIFF raster processing
- Added `numpy>=1.24.0` - array operations

### Technical Details

- 347 tests (42 for landcover, 28 for soilgrids, 34 for HSG)
- Formatting: black, flake8

### Sources

- BDOT10k: https://www.geoportal.gov.pl/en/data/topographic-objects-database-bdot10k/
- CORINE Land Cover: https://land.copernicus.eu/en/products/corine-land-cover
- EEA Discomap: https://image.discomap.eea.europa.eu
- DLR EOC: https://geoservice.dlr.de/eoc/land/wms
- ISRIC SoilGrids: https://soilgrids.org/
- SoilGrids Documentation: https://docs.isric.org/globaldata/soilgrids/

---

## [0.2.0] - 2026-01-18

### Changed - New download architecture

**Simplified download logic:**
- **Sheet code → OpenData (ASC)** - downloading a sheet by sheet code always yields an ASC file
- **BBox → WCS (GeoTIFF)** - downloading by bounding box yields GeoTIFF/PNG/JPEG

**API changes:**
- `download_sheet(godlo)` - always downloads ASC (the `format` parameter was removed)
- `download_hierarchy(godlo, target_scale)` - downloads all sheets as ASC
- `download_bbox(bbox, filename, format)` - **new method** for downloading by bbox
- Removed `construct_url()` from the public API
- `DownloadManager` no longer accepts the `format` parameter in the constructor

### Added

- **ASC download via OpenData** - Automatic URL lookup by WMS GetFeatureInfo
  - Queries to layers: `SkorowidzeNMT2019`, `SkorowidzeNMT2018`, `SkorowidzeNMT2017iStarsze`
  - Download from `opendata.geoportal.gov.pl`

- **SheetParser.get_bbox()** - Calculating the sheet bounding box
  - Supported CRS: `EPSG:2180` (PL-1992), `EPSG:4326` (WGS84)
  - Coordinate transformation through `pyproj`

- **BBox** - New data type in the public API

- **GugikProvider.download_bbox()** - Downloading by bounding box from WCS

### Dependencies

- Added `pyproj>=3.6.0` to requirements

### Technical Details

- 245 tests

## [0.1.0] - 2026-01-17

### Added

- **SheetParser** - Parser for Polish topographic map sheet identifiers (godlo)
  - Support for scales 1:1,000,000 to 1:10,000
  - Support for "1992" coordinate system layout
  - Hierarchy navigation: `get_parent()`, `get_children()`, `get_hierarchy_up()`
  - Descendant enumeration: `get_all_descendants(target_scale)`
  - Special handling for 1:500k to 1:200k division (36 sheets per section)

- **DownloadManager** - Coordinated download of NMT data
  - Single sheet download: `download_sheet(godlo)`
  - Hierarchy download: `download_hierarchy(godlo, target_scale)`
  - Progress callbacks with `DownloadProgress` dataclass
  - Skip existing files option for resumable downloads
  - Missing sheets detection: `get_missing_sheets()`

- **GugikProvider** - Integration with GUGiK WCS service
  - GeoTIFF and Arc/Info ASCII Grid format support
  - Retry logic with exponential backoff (3 attempts)
  - 30-second timeout per request

- **FileStorage** - Hierarchical file storage management
  - Automatic directory structure based on godlo components
  - Atomic writes (temp file + rename)
  - Path generation: `data/N-34/130/D/d/2/4/N-34-130-D-d-2-4.tif`

- **CLI** - Command-line interface
  - `kartograf parse <sheet_code>` - Display sheet information
  - `kartograf parse <sheet_code> --hierarchy` - Show hierarchy to 1:1M
  - `kartograf parse <sheet_code> --children` - Show direct children
  - `kartograf download <sheet_code>` - Download single sheet
  - `kartograf download <sheet_code> --scale <scale>` - Download hierarchy
  - Options: `--format`, `--output`, `--force`, `--quiet`

- **Public API** - Clean imports from main module
  - `from kartograf import SheetParser, DownloadManager`
  - All exceptions: `KartografError`, `ParseError`, `ValidationError`, `DownloadError`
  - Providers: `BaseProvider`, `GugikProvider`

- **Test Coverage** - 97% coverage with 235 tests
  - Unit tests for all modules
  - Integration tests for complete workflows

### Technical Details

- Python 3.12+ required
- Single dependency: `requests>=2.31.0`
- Project structure follows src layout
- Configured with black, flake8, pytest

[Unreleased]: https://github.com/Daldek/Kartograf/compare/v0.20.1...HEAD
[0.20.1]: https://github.com/Daldek/Kartograf/compare/v0.20.0...v0.20.1
[0.20.0]: https://github.com/Daldek/Kartograf/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/Daldek/Kartograf/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/Daldek/Kartograf/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/Daldek/Kartograf/compare/v0.16.3...v0.17.0
[0.16.3]: https://github.com/Daldek/Kartograf/compare/v0.16.2...v0.16.3
[0.16.2]: https://github.com/Daldek/Kartograf/compare/v0.16.1...v0.16.2
[0.16.1]: https://github.com/Daldek/Kartograf/compare/v0.16.0...v0.16.1
[0.16.0]: https://github.com/Daldek/Kartograf/compare/v0.15.4...v0.16.0
[0.15.4]: https://github.com/Daldek/Kartograf/compare/v0.15.3...v0.15.4
[0.15.3]: https://github.com/Daldek/Kartograf/compare/v0.15.2...v0.15.3
[0.15.2]: https://github.com/Daldek/Kartograf/compare/v0.15.1...v0.15.2
[0.15.1]: https://github.com/Daldek/Kartograf/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/Daldek/Kartograf/compare/v0.14.1...v0.15.0
[0.14.1]: https://github.com/Daldek/Kartograf/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/Daldek/Kartograf/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/Daldek/Kartograf/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/Daldek/Kartograf/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/Daldek/Kartograf/compare/v0.10.1...v0.11.0
[0.10.1]: https://github.com/Daldek/Kartograf/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/Daldek/Kartograf/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/Daldek/Kartograf/compare/v0.8.2...v0.9.0
[0.8.2]: https://github.com/Daldek/Kartograf/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/Daldek/Kartograf/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Daldek/Kartograf/compare/v0.7.2...v0.8.0
[0.7.2]: https://github.com/Daldek/Kartograf/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/Daldek/Kartograf/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/Daldek/Kartograf/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/Daldek/Kartograf/compare/4cec5d87b9aad1ffdb59693ec7163c7c97540983...v0.6.1
[0.6.0]: https://github.com/Daldek/Kartograf/compare/v0.5.0...4cec5d87b9aad1ffdb59693ec7163c7c97540983
[0.5.0]: https://github.com/Daldek/Kartograf/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/Daldek/Kartograf/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/Daldek/Kartograf/compare/b31c801bceaaa218eb43466cba624709a2100376...v0.4.0
[0.3.2]: https://github.com/Daldek/Kartograf/compare/v0.3.1...b31c801bceaaa218eb43466cba624709a2100376
[0.3.1]: https://github.com/Daldek/Kartograf/releases/tag/v0.3.1
[0.3.0]: https://github.com/Daldek/Kartograf/releases/tag/v0.3.0
[0.2.0]: https://github.com/Daldek/Kartograf/releases/tag/v0.2.0
[0.1.0]: https://github.com/Daldek/Kartograf/releases/tag/v0.1.0
