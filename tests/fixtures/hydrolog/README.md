# Hydrolog's answers, frozen

Kartograf does not depend on Hydrolog. Some of its computations are also Hydrolog's, and these files hold
Hydrolog's side; `source` in each names the commit it comes from.

- `hsg_areas.json`: `hydrolog.soil.hsg_statistics` of one raster of soil groups in five CRSs, whole and inside
  a bbox in EPSG:2180. The raster is not stored: `raster.code` gives the code of every cell, and a case the
  north-west corner and the cell size. Made in Hydrolog's environment by writing each raster with rasterio
  (`uint8`, nodata 0) and calling `hsg_statistics(path)` and `hsg_statistics(path, bbox=…, bbox_crs="EPSG:2180")`.
  Compared by `tests/unit/test_hsg_areas.py`.
- `texture_hsg.csv`: Hydrolog's table of the hydrologic group of a USDA texture class, byte for byte;
  `texture_hsg.json` names its version (`hydrolog.texture.TEXTURE_HSG.formula_version`), its commit and its
  SHA-256. Compared by `tests/unit/test_texture_table.py`.
- `usda_texture_classes.csv`, `texture-cases.json`, `hsg-cases.json`: Hydrolog's table of the limits of the
  USDA texture classes and the reference cases of its specs `usda_texture` and `texture_hsg`, byte for byte;
  `soil_specs.json` names the commit and the SHA-256 of each, and the versions of the two specs. Compared by
  `tests/unit/test_soil_formulas.py`; the program reads the same table from `_data/`.

When Hydrolog changes one of them, make the file again with its commit; a difference is a change of Kartograf's
`computation_version` too.
