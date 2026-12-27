# ADR-076: The catchments of CAMELS-CZ: a shapefile is one file of the store

**Date:** 2026-12-25
**Status:** Accepted
**Amends:** [ADR-062](0062-camels-pl-catchments-and-gauging-stations.md) (a file of a release may have several members), [ADR-045](../DECISIONS.md#adr-045-public-store-reading-api-for-archiwista) (companions in the read API), [ADR-075](0075-a-broken-current-version-is-an-error.md) (a version without its companion is broken), [ADR-044](../DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions) (D7: the provider in a key)
**Standard:** Nogat ECO-086, ECO-088, DEV-19.5, DEV §20, DAT-2.2, DAT-2.3

**Context:** ČHMÚ publishes CAMELS-CZ on Zenodo: attributes, forcing and discharge of its gauges, and the boundaries of
their catchments. The geometry of a CAMELS data set is Kartograf's, the rest Obserwator's (ECO-086). Read on 2026-12-25:

- Record 17769325 (2025-11-30) has no version. Its `CAMELS-CZ.zip` (706,970,757 B) holds the shapefile
  `CAMELS-CZ/shapefiles/camelscz/camelscz_basin_shapes`: 249 polygons in WGS 84, 53.4 MB in five files, 40.2 MB to
  transfer. There is no GeoPackage and no layer of gauges. Fields: `gauge_id` (`camelscz_<code>`), `id` (the number of
  ČHMÚ's station), `ID_FEWS`, `BasinArea` (m²), `CHMI_Googl`. Two polygons have the `id` 216000 (Žatec).
- Record 17593968 (1.1) holds a `.tgz`; record 17338511 (1.0) no file.
- The record says CC BY 4.0, the licence file in the ZIP CC BY-NC 4.0.

A shapefile is several files that are worth nothing apart, and every version of the store had one.

**Options considered:**
- (a) Each file a version of its own, as the JPEG and the world file of a ČÚZK orthophoto. Each would have its own
  directory, so no program could open a stored version, and one of them could change alone - rejected.
- (b) A ZIP or a GeoPackage made by Kartograf. Its bytes would be nobody's: ČHMÚ gives no checksum of them, and a new GDAL
  would make a new version - rejected.
- (c) One version of the `.shp` with the other files beside it, named in its sidecar (chosen).

**Decision:**
1. **Product.** `hydro download --product camels --country cz --whole-country`, the dataset `cz.camelschmu.camels`, the
   segment `hydro/cz_camels_chmu`, the unit `cz_catchments`. The provider is `CAMELSCHMU`, as in Obserwator (DAT-2.3): `CAMELS`
   is CAMELS-PL, and another university prepares a CAMELS-CZ of its own.
2. **Release.** Named by its record, `--release 17769325`, labelled by its date. 17593968 is refused with the reason; ranges
   cannot read one file of a `.tgz`.
3. **Companions.** `ReleaseMember.companions` are the members beside the main one, under its name with another extension. All
   are found, checked (size, CRC, SHA-256) and read before anything is written; one that differs is `ReleaseLayoutError` and
   nothing is stored. The content of the file is that of all of them: a release with another `.dbf` is another version.
4. **Store.** The companions stand in the directory of the version and at the standard path, hard links like the `.shp`.
   Only the `.shp` has a sidecar; its `extra.companions` lists `{name, member, size_bytes, crc32, sha256}`. They are written
   before the sidecar, so a version with a sidecar is whole.
5. **Reading.** `iter_store` and `store list` give one entry; a file that a sidecar names is no `missing_sidecar`. A version
   whose companion is missing or has another size is broken (ADR-075), and `--force` restores it. A companion missing at the
   standard path alone is linked again by the next run. `file_footprint` reads the header of a `.shp`.
6. **A plain write** puts the five files and `ATTRIBUTION.txt` into the directory; the plan and the report list each.
7. **Licence.** CC BY-NC 4.0, the stricter of the two, until the authors say otherwise in writing. The lines are C and CP of
   ČHMÚ, whose the gauges and the boundaries are, and LC, the citation with this licence.
8. **No switch.** Kartograf's servers give plans and scripts, never a file of a store, so there is nothing to hold back. A
   program that shows the catchments decides on its own (Obserwator does not, unless its operator turns CAMELS-CZ on).

**Consequences:**
- A reader of the store that copies a version copies the directory, not the `.shp` alone; Archiwista has to know it before
  the shared store holds CAMELS-CZ (ECO-085).
- The bytes stay as published: both polygons of Žatec, and `BasinArea` as ČHMÚ computed it.
- The fixtures (`kartograf.testing.build_camels_cz_store`) have fictional catchments: nothing of the data is in the package.
