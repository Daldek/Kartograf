# Plan: the footprints of unit files as the boundaries of their units (`file_footprint`)

Approved: requested by the author on 2026-12-06 (Archiwista's map: footprints of unit files as unit boundaries; on a feature branch, no merge or release)

Requirements: DEV-17.4 (a change of the public interface starts with a plan), AGI-7.1 (Archiwista reads
`kartograf.__all__` only), DEV-10.1 and DEV-10.5 (offline tests, recorded answers), DEV-13.2, DEV-3.3 (no merge, tag or
release entry without the author). Decision record: [ADR-065](../decisions/0065-unit-files-are-outlined-by-their-unit.md),
amending [ADR-045](../DECISIONS.md#adr-045-public-store-reading-api-for-archiwista). Branch `feat/unit-outlines` from `origin/develop` (`1c87604e`).

## Goal

Archiwista draws the footprint of each file of a store on its map from `file_footprint`. A file of one
administrative unit - a BDOT10k GeoPackage of a county (`teryt/<code>.gpkg`), the other county and voivodeship
packages of GUGiK, a ČÚZK file of a cadastral territory (`ku/<code>.zip`) - is drawn today as a rectangle. The author
asked on 2026-12-06 that such files show the real boundary of their unit. `file_footprint` gives that boundary, so
Archiwista needs no geometry code of its own; Archiwista's half of the work is done by its agent against the contract
below.

## Where it starts (2026-12-06)

| Fact | Consequence |
|---|---|
| `Footprint(native, wgs84, source)`: envelopes only; `cache` maps `(kind, code)` to `BBox`; unit envelopes from PRG WFS, RUIAN layer 7 and the SM5 index, only with `network=True` ([ADR-045](../DECISIONS.md#adr-045-public-store-reading-api-for-archiwista)) | the boundary is a new field; the cache must hold it too |
| The PRG `GetFeature` of `_teryt_bbox` and the RUIAN query of `_ku_bbox` already return the geometry of the unit (`ms:msGeometry`; `rings`) | the network source needs no new request |
| The registry's whole-country packages: `pl.gugik.prg` `country_files` (`boundaries/pl_prg_shp/country/pl.zip`, 377 MB, SHP members `A00`, `A01`, `A02`, `A03`, `A05`, `A06`, EPSG:4258 by their `.prj`) and `cz.cuzk.ruian` `country_files` (`boundaries/cz_ruian_shp/country/cz.zip`, 251 MB, `1/*.shp` in EPSG:5514); no other whole-country format of either (PRG's GML package is per voivodeship) | the store's own packages give the boundaries without network |
| The author's store holds both packages and 56 BDOT10k counties (`landcover/pl_bdot10k_gpkg`, 112 entries: links and versions) | the real case to measure |
| Measured by Archiwista's agent: header envelopes of the GeoPackages match the PRG county envelopes within about 13 m; all 380 counties of `A02` read in 0.25 s, one by an attribute filter in 0.29 s; a county simplified in about 8 ms | read a PRG layer whole, once per process |
| `KATUZE_P`: 13,073 KUs in 119 MB; an attribute filter decompresses the whole member (0.6-0.75 s per KU), a feature id read only up to the KU (0.01-0.5 s) | the KU codes once, then each KU by its feature id |

## Options

[ADR-065](../decisions/0065-unit-files-are-outlined-by-their-unit.md) records each option with its reason: the envelope only (status quo), the hull of the file's own data, the
unit's boundary (chosen); the order of the sources; the tolerance; where an outline is drawn; the package formats.

## Decision

The unit's boundary, from the cache, the store's whole-country package or (with `network`) the index, simplified with a
tolerance of 10 m in the unit's planar CRS, drawn only where it fits the file ([ADR-065](../decisions/0065-unit-files-are-outlined-by-their-unit.md), decisions 1 to 7).

## Interface changes

In `kartograf.store_geometry`, exported in `kartograf.__all__`:

```python
@dataclass(frozen=True)
class UnitExtent:
    bbox: BBox                              # the unit's envelope in its CRS: EPSG:2180 (TERYT), EPSG:5514 (KU, SM5)
    outline: dict[str, Any] | None = None   # GeoJSON Polygon/MultiPolygon in bbox.crs, 10 m tolerance; None for SM5

@dataclass(frozen=True)
class Footprint:
    native: BBox
    wgs84: BBox
    source: str                             # unchanged: where the envelope came from
    unit: tuple[str, str] | None = None     # ("teryt", 2 or 4 digits) or ("ku", 6 digits); None otherwise
    outline: dict[str, Any] | None = None   # the boundary of unit in EPSG:4326 (7 decimals, exteriors counter-clockwise)

def file_footprint(entry, *, network=False,
                   cache: MutableMapping[tuple[str, str], UnitExtent] | None = None) -> Footprint | None
```

- `cache` holds `UnitExtent` instead of `BBox` (a clean cutover: Archiwista starts a new cache file), read without
  network, filled by index queries and by reads of the store's packages.
- The envelope and its source are chosen as before (request, sheet, header, unit); with the source `unit` one
  `UnitExtent` gives the envelope and the outline.
- With `network=True` a unit file whose header gives the envelope may query the index for its outline (once per
  unit), and its `DownloadError`/`ParseError` propagate as before.
- No document, catalog command or schema changes (`file_footprint` is library API only).

## Modules

| Module | Change |
|---|---|
| `src/kartograf/store_geometry.py` | `UnitExtent`; `Footprint.unit`, `Footprint.outline`; `_unit_extent` (cache, store package, index); `_BoundaryLayer` (a package layer per process, by path, size and mtime, with a lock); `_store_root`; `_teryt_extent` and `_ku_extent` (the envelope and the geometry of one answer); simplification, validity, orientation and rounding; the sanity rule |
| `src/kartograf/providers/pl/prg.py` | `feature_geometry`: the decoding of one feature's `msGeometry`, shared by the land mask and `file_footprint` |
| `src/kartograf/__init__.py` | `UnitExtent` in `__all__` |
| `tests/unit/test_store_geometry.py` | packages built in `tmp_path` (PRG-like `pl.zip` in EPSG:4258, RUIAN-like `cz.zip` in EPSG:5514), recorded answers of PRG WFS and RUIAN, the updated tests of the cache and of the thread pool |
| `tests/fixtures/gugik_prg/real_2026_12_06/`, `tests/fixtures/cuzk/real_2026_12_06/` | one recorded PRG `GetFeature` (Gdynia, `2262`, a `MultiSurface`) and one RUIAN layer-7 answer with rings (`623164`) |
| `tests/contract/test_public_api.py`, `tests/contract/test_typing_consumer.py` | `UnitExtent` exported; the consumer reads `unit`, `outline` and a cache of `UnitExtent`, and a cache of `BBox` is a type error |

## Steps

1. The types, the sources of a unit's extent and the processing in `store_geometry.py`, with the offline tests
   (packages in `tmp_path`, recorded answers).
2. The docs in the same commit: [ADR-065](../decisions/0065-unit-files-are-outlined-by-their-unit.md) and the index, [ARCHITECTURE 3.3.1](../ARCHITECTURE.md#331-public-store-read-access-adr-045-v080), [USAGE](../USAGE.md), [SCOPE](../SCOPE.md), [PRD](../PRD.md), [CHANGELOG](../CHANGELOG.md)
   `[Unreleased]`, [PROGRESS](../PROGRESS.md).
3. The measurement on the author's store (read only), `scripts/gate.sh`, the commit and the push of
   `feat/unit-outlines`. The review and any merge are the author's (DEV-3.3).

## Not in scope

- How envelopes are chosen; SM5 sheets (their envelope is the sheet).
- PRG's voivodeship GML package and the area GeoPackages of PRG and RUIAN ([ADR-065](../decisions/0065-unit-files-are-outlined-by-their-unit.md), C4).
- Archiwista's map and its cache file (Archiwista's agent).
- A merge into `develop` or `main`, a tag, a version or a release entry.

## Risks

- A sidecar whose code does not describe its file would draw a unit elsewhere: the sanity rule draws nothing then.
- A process keeps the WKB of a PRG layer until each unit is read (35 MB for the counties): acceptable for Archiwista's
  server; a new version of the package replaces it.
- GEOS may exceed the tolerance next to the start of a ring (up to 15.2 m on the PRG counties of 2026-12): invisible
  on a map of a county, recorded in [ADR-065](../decisions/0065-unit-files-are-outlined-by-their-unit.md).

## Results (2026-12-06)

Measured on the author's store (read only; on 2026-12-06 at 23:27 it moved from
`/mnt/magazyn/agent-tmp/hydroni/kartograf` to `/mnt/magazyn/agent-tmp/kartograf`, with the same files), with a
throwaway script outside the repository: `file_footprint(entry, cache={}, network=False)` over the 112 GeoPackage
entries of `landcover/pl_bdot10k_gpkg` (`iter_store`; 56 links and 56 versions of 56 counties):

- 112 of 112 carry an outline, from the store's PRG package (56 counties, 56 cache entries); the envelopes and their
  source (`header`) are those without outlines;
- 3.77 s for the 112 calls with the package read once, against 2.60 s for the header envelopes alone with the
  GeoPackage headers in the share's cache (14.3 s cold); again without the cache, the units known to the process,
  2.96 s;
- per county: a median of 1,072 points (163 to 2,221) and 25.5 kB of compact GeoJSON (3.9 to 52.8 kB); Polygons and
  MultiPolygons;
- the header envelopes match the PRG county envelopes in EPSG:2180 within 12.9 m (IoU at least 0.99924).

The store holds no KU file: two KU entries in a scratch store whose `boundaries/` is a link to the real store's took
0.87 s (623164, the codes of `KATUZE_P` read first; 126 points, 3.0 kB) and 0.56 s (779768, at the end of the member;
230 points, 5.5 kB); the envelope of 623164 equals that of the recorded RUIAN layer-7 answer.
