# The national files of the state territories (2026-12-08)

Recorded on 2026-12-08 with `curl` and `kartograf boundaries download --whole-country` (a scratch
store outside the repository) from the registers' public addresses, without an account (ADR-066).

| File | Request | Answer |
|---|---|---|
| `packages.json` `ee_country` | `HEAD https://s3.pilw.io/rp-kemit-kataster/EHAK/omavalitsus_valispiirini_shp.zip` (Maa- ja Ruumiamet, EHAK, the municipalities with their sea border) | 200, 1,771,283 B, `binary/octet-stream`, `ETag`, `Last-Modified`; members in the order of the central directory |
| `packages.json` `lv_country` | `HEAD` of `aw_shp.zip` of the data.gov.lv resource `b643b1b3-223f-4394-9beb-18524f8b0b82` (VZD, the spatial data of the state address register) | 200, 52,604,164 B, `application/zip`, `ETag`, `Last-Modified`; 45 members |
| `packages.json` `sk_country` | `HEAD https://opendata.skgeodesy.sk/static/INSPIRE/Administrative_units/inspire_au_gpkg.zip` (GKU, INSPIRE administrative units) | 200, 47,598,741 B, `application/zip`, `ETag`, `Last-Modified`; `INSPIRE_AU.gpkg`, `_license_terms.pdf` |
| `fi_country.gml.gz` | the GetFeature of `fi.mml.inspire_au` (`url` of its `.headers.json`): `au:AdministrativeUnit`, `resourceId=FI_AU_ADMINISTRATIVEUNIT_COUNTRY_FI`, EPSG:3067 | 200, `text/xml; subtype=gml/3.2`, chunked (no `Content-Length`, `ETag` or `Last-Modified`), 643,746 B unedited, gzipped here; `numberMatched="1" numberReturned="1"`, one MultiSurface of 30,729 vertices |
| `fi_no_unit.xml` | the same GetFeature with `resourceId=FI_AU_ADMINISTRATIVEUNIT_COUNTRY_XX` | 200, an empty `wfs:FeatureCollection`, `numberMatched="0" numberReturned="0"` |
| `lt_country_one_county.geojson.gz` | `GET https://www.registrucentras.lt/aduomenys/?byla=adr_gra_apskritys.json` (Registru centras, the counties of the address register) | 200, `application/json`, no `Content-Length` or validators, 9,590,360 B; reduced here to its members before `features` (`type`, `crs` EPSG:3346) and one real feature, the smallest county (Taurages apskr.), written compactly and gzipped |

The tests build small ZIPs with the recorded member names (`tests/support/fake_packages.py::zip_bytes`);
the `HEAD` headers give the real sizes (`WHOLE_COUNTRY_SIZE`). Tests:
`tests/integration/test_collections_borders.py`.
