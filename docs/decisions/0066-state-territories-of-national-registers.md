# ADR-066: The state territories of national registers

**Date:** 2026-12-08
**Status:** Accepted (step K of Nogat's plan `docs/plans/2026-12-08-obserwator-national-services.md`, approved by
the author on 2026-12-08: „chyba ze bedzie ostry konflikt z licencja”; developed on the branch
`feat/state-borders`, released in 0.12.0); amends [ADR-042](../DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data) (D2: `--whole-country` of countries without areas; the unit package kinds
`gml` and `geojson`)
**Standard:** Nogat 1.x: DEV-10.1 (offline tests on recorded answers), DEV-13.2 (every request through
`transport/http.py`), DEV §20 (the registers' lines come with step N of the plan)

**Context:** Obserwator checks that each station lies in its country and draws the countries as its map's
background from the official state borders it packages with `scripts/build_borders.py` (its [ADR-018](../DECISIONS.md#adr-018-threadpoolexecutor-for-parallel-downloads)) out of the
national files Kartograf downloads: PRG for Poland, RUIAN for Czechia. Its next minor adds Sweden, Finland, Estonia,
Lithuania, Latvia, Denmark and Slovakia, so Kartograf has to download the official territory of each from its
national register, as it does PRG's and RUIAN's (`boundaries download --product admin --whole-country`). Kartograf's
countries were PL and CZ only: `--country pl|cz|auto`, the envelopes of `--country auto`, the values per country
(`pl=...,cz=...`). Each register was read live on 2026-12-08 (`tests/fixtures/borders/README.md`).

**Options:**
- A) New countries like PL and CZ: envelopes in `_COUNTRIES`, `auto` and per-country values. Every area near
  their borders would split into countries without any product of theirs, and the per-country values would name
  countries no option has.
- B) Countries of national files only (chosen): a country whose only selection is `--whole-country` of the
  product `admin`.
- C) A third-party border (EuroGeographics, GISCO): not the registers the plan asks for.

**Decision:** B.

1. **Countries.** `FILE_COUNTRY_KEYS = ("ee", "fi", "lt", "lv", "sk")` (`download/options.py`): `--country` of a
   collection group offers them where a product has their file (`collection_countries`), in `--help` as
   `ee (MaRu)`, `fi (MML)`, `lt (RC)`, `lv (VZD)`, `sk (GKU)`. They have no `CountryProfile`, so `auto` never splits
   an area into them; another selection with them is `collections.national_file_country`
   (`--country fi ... --whole-country instead of --bbox`). Elevation, imagery and the per-country values keep
   `pl`, `cz`.
2. **Sources** (`sources/registry.py`, `_STATE_FILE_SOURCES`; product `admin`, one `country_files` channel of one
   variant, stored as published in `boundaries/<country>_<dataset>_<format>/country/<country>.<ext>`):

   | Key | Register, file | CRS | Signal | Territory |
   |---|---|---|---|---|
   | `ee.maru.ehak` | Maa- ja Ruumiamet, EHAK `omavalitsus_valispiirini_shp.zip` (78 municipalities, 1.8 MB) | EPSG:3301 | `http` | with the territorial sea and the large lakes |
   | `fi.mml.inspire_au` | Maanmittauslaitos, INSPIRE AU WFS, one GetFeature of the state unit by its `resourceId` (0.6 MB) | EPSG:3067 | `none` | with the sea areas |
   | `lt.rc.address_register` | Registru centras, address register `adr_gra_apskritys.json` (10 counties, 9.6 MB) | EPSG:3346 | `none` | to the coastline, the Lithuanian part of the Curonian Lagoon included |
   | `lv.vzd.address_register` | VZD, the spatial data of the state address register `aw_shp.zip` (Novadi and the Pilsetas of `VKUR_TIPS` 101, 53 MB) | EPSG:10306 | `http` | to the coastline |
   | `sk.gku.inspire_au` | GKU Bratislava, INSPIRE AU `inspire_au_gpkg.zip` (the unit of `nationalLevel` 1stOrder, 48 MB) | EPSG:4258 | `http` | landlocked |

   A ZIP names the members of the state's layers in `members` (a changed layout is no version). The Finnish request
   asks for one feature by its identifier, never pages and sends no filter (the service's firewall refuses an FES
   filter in a GET); its answer carries its `timeStamp`, so `--force` always makes a new version.
3. **Two kinds of a unit package file** (`FileKind`, `FILE_SUFFIX` in `sources/descriptor.py`): `gml`, the answer of
   one WFS 2.0 GetFeature, an XML content type accepted, its root a `FeatureCollection` whose `numberReturned`
   equals its `numberMatched` and is not 0; `geojson`, an object naming `"FeatureCollection"` in its head. HTML is
   refused before the transfer, an `ows:ExceptionReport` or an empty answer after it. GDAL writes a `.gfs` beside a
   GML it opens unless the open option `WRITE_GFS=NO` is given: a reader of a store opens it so.
4. **Licences.** Each register's own (`LicenseInfo`, `messages/legal.py`): CC BY 4.0 for MML, RC, VZD and GKU,
   `EE-MTP-open-data` for Maa- ja Ruumiamet (its open data under the terms of use of its land operations platform:
   commercial use, derivatives and redistribution with the source and the data's date). No row of Nogat DEV §20
   names them yet (`line` None), so the sidecar carries the register's own words; the date a formula asks for is
   the file's (`downloaded_at`, the Estonian `EKSPORT`). Step N of the plan adds their lines; a `line` then fills
   them.
5. **Sweden and Denmark are not in this step.** Lantmäteriet's „Kommun, Län och Rike Nedladdning” is served only
   with HTTP Basic credentials of a Geotorget account holding the product's permission, and DAGI's `Danmark` only
   with an API key of a Datafordeler user; both answered 401 without them. Neither licence conflicts (CC BY 4.0),
   but no download was possible without the author's accounts and no credential code is written blind: they come in
   a follow-up with a live answer.

**Consequences:** Obserwator reads the five files from a store built by `boundaries download --product admin
--whole-country --country ee|fi|lt|lv|sk`; its packaged borders keep the territorial sea of Finland and Estonia as
PRG's, and the coastline of Lithuania and Latvia. The Latvian file changes daily and the Lithuanian and Finnish ones
have no validator, so `--upgrade` and `--force` bring new versions as often as the registers rebuild them. A new
country of national files is a descriptor, a key of `FILE_COUNTRY_KEYS` and its texts.
