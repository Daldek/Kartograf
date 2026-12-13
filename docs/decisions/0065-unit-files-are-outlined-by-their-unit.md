# ADR-065: Unit files are outlined by their unit

**Date:** 2026-12-06
**Status:** Accepted (requested by the author on 2026-12-06 for Archiwista's map; developed on the branch
`feat/unit-outlines`, merged into `develop` and released in 0.11.0 on the author's approval of 2026-12-06); amends [ADR-045](../DECISIONS.md#adr-045-public-store-reading-api-for-archiwista) (`file_footprint`: `Footprint.unit` and
`Footprint.outline`, a cache of `UnitExtent`, the store's boundary packages)
**Standard:** Nogat 1.x: AGI-7.1 (the consumer reads `kartograf.__all__` only), DEV-10.1 (offline tests on recorded
answers), DEV-13.2 (the index queries go through `transport/http.py`)

**Context:** Archiwista draws the footprint of each file of a store on its map from `file_footprint` ([ADR-045](../DECISIONS.md#adr-045-public-store-reading-api-for-archiwista)), which
gives envelopes only: `Footprint(native, wgs84, source)`. A file of one administrative unit - a BDOT10k GeoPackage of a
county (slot `teryt/<code>.gpkg`, its envelope from the GeoPackage header, `gpkg_contents`), the other `teryt/` packages
of GUGiK, a ČÚZK file of a cadastral territory (slot `ku/`) - is drawn as a rectangle, which on a map of neighbouring
counties covers parts of its neighbours. On 2026-12-06 the author asked that such files show the boundary of their
unit. Archiwista may not compute footprints itself (it uses `kartograf.__all__` only), so the boundary has to come from
`file_footprint`. Archiwista's agent measured on the author's store (56 BDOT10k counties, the 377 MB PRG package on a
share): the header envelopes of the GeoPackages match the PRG county envelopes within about 13 m (IoU ≥ 0.999); reading
all 380 counties of `A02_Granice_powiatow` takes 0.25 s, one county by an attribute filter 0.29 s, simplifying a county
about 8 ms; RUIAN's `KATUZE_P` holds 13,073 KUs in 119 MB.

**Options:**
- A) The envelope only (the status quo): rectangles that overlap the neighbouring units on the map.
- B) The hull of the file's own data: every feature of a county's GeoPackage read (BDOT10k: hundreds of thousands of
  features, minutes per file and gigabytes over a share for a store; a ZIP package first unpacked), and a hull is not
  the unit's boundary (a county whose data leaves a corner empty).
- C) The unit's boundary (chosen), from the caller's cache, the store's own whole-country boundary package (PRG,
  RUIAN) or the unit index Kartograf already asks for the envelope (PRG WFS, RUIAN layer 7), whose answers carry the
  geometry. Within C:
  - C1) The order of the sources: the cache (no I/O), then the store's package (no network; read once per process),
    then the index, only with `network=True` as before (chosen). The package before the index keeps a store with the
    package offline and draws the boundary its owner downloaded.
  - C2) The simplification: none (on average about 5,700 points and 92 kB of WKB per county of PRG); 1 m (little
    gain); 10 m (chosen: a median of about 1,050 points and 25 kB of GeoJSON per county, well below a pixel of a map of
    a county); 100 m (corners visible on the map of a gmina).
  - C3) Where an outline is drawn: on every file whose unit key names a unit (a wrong code of a sidecar would draw the
    file elsewhere), or only when the boundary fits the file's envelope (chosen: the sanity rule, decision 7).
  - C4) The package formats: the whole-country packages of PRG and RUIAN are published as shapefiles only (the
    registry: `pl.gugik.prg` and `cz.cuzk.ruian`, channel `country_files`, token `shp`). PRG's voivodeship package
    (`boundaries/pl_prg_gml/teryt/<woj>.zip`) is GML, which GDAL reads only after scanning its schema and whose
    application schema it may try to resolve over the network; the area GeoPackages of PRG and RUIAN hold the units of
    an area, not a given unit. Neither is read (chosen); a store with only those gets the boundary from the cache or,
    with `network`, from the index.

**Decision:** C, with C1, C2 at 10 m, C3 by the sanity rule and C4 the whole-country shapefiles.

1. **The types** (`kartograf.store_geometry`, in `kartograf.__all__`). `UnitExtent(bbox, outline=None)` is the extent of
   a unit of a unit index: `bbox` its envelope in the unit's CRS (EPSG:2180 for TERYT, EPSG:5514 for KU and SM5),
   `outline` a GeoJSON `Polygon` or `MultiPolygon` of its boundary in `bbox.crs` (plain lists, coordinates rounded to
   centimetres, exterior rings counter-clockwise), `None` for an SM5 sheet (its envelope is the sheet) and for a unit
   whose index gave an envelope without a usable boundary. `Footprint` grows `unit: tuple[str, str] | None = None` and
   `outline: dict[str, Any] | None = None`; `source` keeps its meaning: where the envelope came from.
2. **The cache.** `file_footprint(entry, *, network=False, cache=None)`: `cache` maps `(kind, code)` (kinds `teryt`,
   `ku`, `sm5`) to `UnitExtent` - a clean cutover from `BBox`: Archiwista, the only consumer, starts a new cache file. It
   is read without network and filled by index queries and by reads of the store's packages.
3. **The envelope** is chosen as before: request, sheet, header, unit. When the source is `unit`, the same
   `UnitExtent` gives the envelope and the outline.
4. **The unit and its outline.** A file whose unit key is of kind `teryt` (a 2- or 4-digit code) or `ku` (6 digits)
   gets `unit` whichever source gave its envelope, and its unit's extent comes from (1) `cache`, (2) the store's package,
   (3) with `network` the index: PRG WFS `GetFeature` filtered by `JPT_KOD_JE` (the request of the envelope; the
   `gml:Polygon` or `gml:MultiSurface` of `ms:msGeometry`, `posList` in the axis order N,E of
   `urn:ogc:def:crs:EPSG::2180`) and RUIAN `MapServer/7` (`returnGeometry=true`; ArcGIS rings in EPSG:5514, exterior
   rings clockwise). An SM5 sheet keeps its envelope only. With `network` the index is asked for a unit the cache and
   the store do not know also when the header gives the envelope, and its `DownloadError` and `ParseError` propagate as
   before.
5. **The store's package.** The root of the entry's store follows from the depth of its path (kind, segment and
   hierarchy; [ARCHITECTURE 3.3](../ARCHITECTURE.md#33-canonical-data-layout)). The packages are the standard paths `boundaries/pl_prg_shp/country/pl.zip` (member
   `A02_Granice_powiatow.shp` for a 4-digit code, `A01_Granice_wojewodztw.shp` for a 2-digit one, field `JPT_KOD_JE`,
   EPSG:4258 by its `.prj`) and `boundaries/cz_ruian_shp/country/cz.zip` (`1/KATUZE_P.shp`, field `KOD`, EPSG:5514), read
   through GDAL's `/vsizip/` (pyogrio), never extracted. A PRG layer is read whole once; of `KATUZE_P` the codes are
   read once without geometry and each KU by its feature id (about 0.25 s for one KU of the real package; an attribute
   filter decompresses the whole 119 MB, 0.6-0.75 s). A process keeps each layer, by the package's path, size and mtime
   (a new version at the standard path is read again), and the extent of each unit read from it; a lock per layer makes
   concurrent calls wait for one read.
6. **The processing.** A boundary is moved to the unit's planar CRS (EPSG:2180 for TERYT: the PRG package is in
   EPSG:4258 and moved by `pinned_transform`; EPSG:5514 for KU), simplified by `shapely.simplify(tolerance=10 m,
   preserve_topology=True)`, made valid (`make_valid`), and only its polygonal parts are kept; `UnitExtent.bbox` is the
   envelope of the full boundary (of the index: its `gml:boundedBy`, the envelope of its rings). The WGS84 outline is
   the planar outline moved by `pinned_transform(unit_crs, "EPSG:4326")`, rounded to 7 decimals, exterior rings
   counter-clockwise like `SheetOutline.outline`. A boundary that cannot be read, parsed or moved gives no outline (a
   debug log), never an exception.
7. **The sanity rule.** An outline is attached only when the intersection of its WGS84 envelope with the file's WGS84
   envelope covers at least half of the smaller of the two: a sidecar's code that does not describe the file draws
   nothing on it.

**Consequences:**
- Archiwista draws a county or a KU as its boundary. On the author's store every entry of the 56 BDOT10k counties gets
  its county from the store's PRG package without network (the plan [`docs/plans/2026-12-06-unit-outlines.md`](../plans/2026-12-06-unit-outlines.md),
  Results).
- `Footprint` grows two fields with defaults, and its equality compares the outline. `cache` holds `UnitExtent`: a
  consumer's cache of `BBox` is dropped (Archiwista starts a new cache file).
- With `network=True` a unit file whose header gives the envelope may query the index for its outline (once per unit,
  then the cache) and fail with the index's `DownloadError`.
- Memory of a process: a PRG layer holds the WKB of its units until each is read (35 MB for the 380 counties, 7 MB for
  the 16 voivodeships), then the outlines of the units read; `KATUZE_P` holds its 13,073 codes and the KUs read.
- GEOS keeps a simplified ring within the tolerance but next to the ring's start, a point it may move: on the PRG
  counties of 2026-12, 16 of 380 outlines lie more than 10 m from the boundary somewhere (at most 15.2 m; the two
  largest next to the start of a ring, as on the synthetic county of the tests, 10.8 m).
- Not read: PRG's voivodeship GML package and the area GeoPackages of PRG and RUIAN (C4).
