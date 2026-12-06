# A RUIAN cadastral territory with its geometry (2026-12-06)

Recorded on 2026-12-06 with `requests` (a one-off script outside the repository) from
`ags.cuzk.gov.cz/arcgis`. The body is `response.content`, unedited; `<file>.headers.json` holds the
full `url`, the `status`, the `Content-Type` and the `ETag` (the format of
`tests/conftest.py::recorded_response`; no `Last-Modified`).

| File | Request | Answer |
|---|---|---|
| `ruian_7_where_623164.json` | the query of `store_geometry._ku_extent("623164")` through `CuzkClient.query`: `RUIAN/MapServer/7/query` with `f=json`, `outFields=kod`, `returnGeometry=true`, `resultOffset=0`, `resultRecordCount=2000`, `where=kod=623164`, `outSR=5514` | 200, 38,412 B: one feature, `kod` 623164 (Český Těšín) as an integer, `geometryType` `esriGeometryPolygon`, `spatialReference` 102067 (`latestWkid` 5514) |

Facts of the answer:

- one ring of 931 points, closed and clockwise (the exterior ring of an ArcGIS polygon), in EPSG:5514
  with the binary noise of the service (`-446829.48000000045`);
- its envelope is x -448801.03 to -446536.33, y -1117202.02 to -1111575.03, the envelope of KU 623164
  in `1/KATUZE_P.shp` of the RUIAN whole-country package of the same day.

Tests: `tests/unit/test_store_geometry.py` answers only a request equal to `url` (address and every
query parameter).
