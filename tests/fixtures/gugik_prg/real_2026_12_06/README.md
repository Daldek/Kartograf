# A PRG WFS county with its geometry (2026-12-06)

Recorded on 2026-12-06 with `requests` (a one-off script outside the repository) from the public
service `https://mapy.geoportal.gov.pl/wss/service/PZGIK/PRG/WFS/AdministrativeBoundaries` (WFS 2.0.0,
MapServer). The body is `response.content`, unedited; `<file>.headers.json` holds the full `url`, the
`status` and the `Content-Type` (the format of `tests/conftest.py::recorded_response`; the answer had
no `ETag` or `Last-Modified`).

| File | Request | Answer |
|---|---|---|
| `prg_a02_2262.xml` | the GetFeature of `store_geometry._teryt_extent("2262")`: `SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=ms:A02_Granice_powiatow&SRSNAME=urn:ogc:def:crs:EPSG::2180&COUNT=2` and the `FILTER` `JPT_KOD_JE = 2262` (FES 2.0 `PropertyIsEqualTo`) | 200, 60,349 B, `numberMatched="1" numberReturned="1"`: the city county of Gdynia with every attribute and its geometry |

Facts of the answer:

- the feature's `gml:boundedBy` is the envelope of the county, N 728860.488210-751216.680583,
  E 458427.754663-494188.346130 (`srsName="urn:ogc:def:crs:EPSG::2180"`, axis order N,E);
- `ms:msGeometry` is a `gml:MultiSurface` of two `gml:Polygon` without interior rings: a part of 10
  points and the county of 2,014; every `gml:posList` has `srsDimension="2"` and the axis order N,E;
- the geometry is the full resolution of PRG (the request asks for no simplification), so the 10 m
  outline of ADR-065 has far fewer points.

Tests: `tests/unit/test_store_geometry.py` answers only a request equal to `url` (address and every
query parameter).
