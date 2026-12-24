# ADR-068: True areas of the soil groups in every projection, and `computation_version` of `soil hsg`

**Date:** 2026-12-24
**Status:** Accepted
**Standard:** Nogat 1.12: CMP-2.9 (`computation_version`), DEV-10.1 (offline tests), ERR-1 (one registry code)

**Context:** `hsg_statistics` promised square metres "regardless of the raster CRS" and kept it for geographic
rasters only. In a projected CRS it took the plane area of a cell: 0.06 to 0.08 % off in EPSG:2180, 2.5 times the
true area in EPSG:3857 at 51° N, square feet in a CRS in feet. A raster without a CRS had plane areas in an unknown
unit. Hydrolog corrected the same computation in its `soil hsg-stats` (its ADR-0084), so one raster would have two
answers.

**Options considered:**
- (a) Calling Hydrolog. Kartograf does not depend on it, and a downloader should not depend on an analysis tool -
  rejected.
- (b) Reprojecting to an equal-area CRS. Resampling changes the cells that are counted - rejected.
- (c) A notice beside the plane areas. The wrong number stays in the result - rejected.
- (d) The method of Hydrolog's ADR-0084 in Kartograf, compared with Hydrolog's numbers by a test (chosen).

**Decision:**
1. **The method** (`kartograf.hydrology.areas`). The area of a cell is its area on the ellipsoid of the raster's
   CRS. In a geographic CRS one cell of each row is measured as a polygon on the ellipsoid. In a projected one the
   plane area is divided by the areal scale of the projection: the geodesic area of a square of 1 km around a node
   over its plane area, at nodes at most 10 km apart, bilinear between them. The areas are within 1e-5 of the true
   ones. The raster is read in blocks of rows, and only the window the request area can touch is measured.
2. **One method, tested.** `tests/fixtures/hydrolog/hsg_areas.json` holds Hydrolog's areas and counts of one
   raster in EPSG:2180, 3035, 4326, 3857 and 32633, whole and inside a bbox, with the commit that gave them;
   `tests/unit/test_hsg_areas.py` compares Kartograf's with them within 1e-9.
3. **Or none.** Cells without a true area are a `NoTrueAreaError` (`data_error`, reason `no_true_area`,
   `details.path`): no CRS, a CRS that is not of the Earth or does not place the raster on it, a raster beyond the
   domain of its projection, a rotated raster in a geographic CRS.
4. **`computation_version`.** A command may declare the version of its computation (`Command.computation_version`);
   `commands list`, `commands schema` and the result envelope publish it. `soil hsg` declares 2: its areas can
   differ from those of the releases up to 0.14.1, which published none. The other commands fetch or list and
   publish none.

**Consequences:** The areas of a SoilGrids raster (EPSG:4326) do not change; those of `hsg_from_rasters` in EPSG:2180
change by less than 0.2 %. The shares of the groups change in the last digits only.
