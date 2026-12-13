# ADR-067: EMODnet's bathymetry and coastline of the European seas: the group `sea`

**Date:** 2026-12-10
**Status:** Accepted (step K1 of Nogat's plan `docs/plans/2026-12-09-koga.md`, approved by the author on 2026-12-10,
decision 14: „EMODnet only, without national depth data”; the basin outline dropped for good by the author's
decision 15 of the same day; developed on the branch `feat/emodnet`, released in 0.12.0)
**Standard:** Nogat 1.x: DEV-10.1 (offline tests on recorded answers), DEV-13.2 (every request through
`transport/http.py`), DEV §20 (no `emodnet` line yet: decision 10), [ADR-044](../DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions) (no default that chooses the data),
[ADR-062](0062-camels-pl-catchments-and-gauging-stations.md) (the release default of a published data set)

**Context:** Koga, the regional hydrodynamic model of the Baltic (D-Flow FM) of the Nogat plan, needs the depth of
the sea and the coastline. Kartograf had neither: its sources were national (PL, CZ and the state territories of
[ADR-066](0066-state-territories-of-national-registers.md)) or global soil and land cover. The author decided (plan decision 14) that the depth comes from EMODnet
only, without national depth data, and on 2026-12-10 (plan decision 15) that the outline of the Baltic's drainage
basin is dropped: E-HYPE gives Koga the discharge at every river mouth, and a later comparison with Polish gauges
uses the CAMELS-PL or PGW catchments. EMODnet Bathymetry publishes, read live on 2026-12-10:

- the Digital Terrain Model of the European seas, release DTM 2024 (published 2024-12-31, record and DOI
  10.12770/cf51df64-56f9-4a99-b1aa-36b8d7b743a1, CC BY 4.0, „do not use for navigation”): a grid of 1/16 arc
  minute (1/960 degree, about 115 m) in EPSG:4326 over 36 W to 43 E, 15 N to 90 N, with seven layers
  (`elevation` positive up, `value_count`, `cdi_index`, `interpolation_flag`, `elevation_max`, `elevation_min`,
  `stdev`); served (1) by ERDDAP griddap under a release-pinned id (`bathymetry_dtm_2024`, older ids for 2022 and
  2020) as NetCDF-3, (2) by the WCS `https://ows.emodnet-bathymetry.eu/wcs` as the coverage `emodnet__mean`, always
  the current release (older ones under `emodnet__mean_2022` and so on), and (3) as 58 published tiles of a grid of
  eight columns of 9.875 degrees from 36 W and eight rows of 9.375 degrees from 90 N (`A1` to `H8`, plus a 59th,
  `caribbean`, on another grid), each a ZIP of one file per format: LAT as NetCDF (242-261 MB for D5 and D6),
  GeoTIFF or ESRI ASCII, and MSL as ESRI ASCII only (80-81 MB);
- the World Coastline: release 2022 (published 2023-03-15, DOI 10.12770/36821cff-56db-4e96-8426-ddfe68240c4b,
  CC BY 4.0, satellite-derived by Deltares from Sentinel-2 and Landsat-8 of 2013-2020 with the GTSM tide model), one
  ZIP of 812,964,074 B whose inner ZIPs are stored, one shapefile per vertical level (LAT 199,598,963 B, MSL
  189,202,822 B, HAT 190,548,863 B), beside an OSM-derived coastline (229 MB); and release 2024 (record
  be8828f0-9390-4e5d-8f30-6831463d4d4b), one ZIP of 2,555,020,792 B whose inner archives are deflated (the
  satellite coastline of Europe 2.2 GB, the OSM one 283 MB).

EMODnet asks for the citation of the release („How to cite”) and for its acknowledgement of data products: „This
data product was created by EMODnet (https://emodnet.ec.europa.eu/en/), and is owned by the EU and licensed under
the Creative Commons Attribution 4.0 International (CC BY 4.0) license.” Not every source survey is open; EMODnet
has the right to use them in the DTM.

**The vertical reference of the DTM.** EMODnet publishes the grid relative to the Lowest Astronomical Tide (ERDDAP:
„Elevation relative to Lowest Astronomical Tide datum”), and its MSL tiles add the LAT-to-MSL difference of
Deltares' GTSM tide model. The composite grids it is built of keep the datum their providers state. In the Baltic
(the WFS layer `emodnet:source_references`, release 2024, 9-31 E, 53-66.5 N, and the Sextant record of each
source): Sweden (SMA TER300 and EEZ20, SGU) „Baltic Sea Chart Datum 2000 (MSL)”; Finland (FTA FINCHART, FTA200),
Latvia (LATCHART) and Lithuania (LITHCHART) BSCD2000 (MSL), LITHDTM2024 none stated; Poland (Hydrographic Office of
the Polish Navy, POL200M) „PL-EVRF2007NH (= BSCD2000)”, POL500M none stated; Denmark DDM2024_50m MSL (DKMSL(2022)),
DDM2022_50m „a combination of MLWS, LAT and DVR90”, D500M LAT, DKSJK MWL, the EOMAP satellite grids denmark2024 MSL
and denmark2001 LAT; Norway (Norway_BalticSeaRegion_2022) LAT; Germany (BSH GERMANY-BALTIC-SEA-DTM, IOWTOPO2),
Estonia (E50M, Estonia_DTM), Russia (KALDTM) and BSHC BSBD none stated; the GEBCO and IBCAO fill MSL. So the „LAT”
grid of the Baltic is mostly BSCD2000, which is close to mean sea level, and the MSL tiles there add GTSM's LAT-MSL
offset to data that were not LAT.

The Szczecin Lagoon, read for Koga on 2026-12-10: the cutout 13.9-14.8 E, 53.6-54.0 N against the polygons of
`emodnet:source_references` (26 polygons of 7 sources intersect it); each `cdi_index` of a water cell (`elevation`
below -0.5 m) was mapped to the source polygon holding most of its cells (the index points into a reference list
that only the NetCDF tiles carry, 261 MB for D6), and the state border approximated by the line 14.212 E 53.866 N
to 14.262 E 53.748 N:

| Part | Water cells | Sources | Stated datum |
|---|---|---|---|
| German, Kleines Haff | 30,503 | 99.3 % GERMANY-BALTIC-SEA-DTM (EDMO 1850, BSH), 0.7 % POL200M | none: the record's vertical field holds the placeholder „VerticalDatum” |
| Polish, Wielki Zalew | 47,085 | 96.0 % POL200M (EDMO 1360, Hydrographic Office of the Polish Navy), 4.0 % GERMANY-BALTIC-SEA-DTM along the border | „Vertical reference is PL-EVRF2007NH (= Baltic Sea Chart Datum BSCD2000)” |
| Pomeranian Bay north of 53.93 N | 30,418 | 69.3 % POL200M, 16.0 % GERMANY-BALTIC-SEA-DTM, 14.7 % three survey CDIs of EDMO 96 (3211710, 3211811, 3211609) | the surveys' reports not read (the CDI service answered 503) |

`interpolation_flag` is 1 („absence of real soundings data”) on 30,500 of the 30,503 German and 46,743 of the
47,085 Polish lagoon cells: the lagoon is the two national grids, not soundings. The „LAT” grid of the lagoon is
therefore BSCD2000 (= PL-EVRF2007-NH) in its Polish part and of an unstated datum in its German part, and an MSL
tile would add GTSM's LAT-to-MSL offset to both.

**Options:**

1. Engine.
   - A) Collection products (`download_collection`, a channel with parameters, [ADR-042](../DECISIONS.md#adr-042-channel-engines-unit_package-feature_bbox-atom_files-and-plan-cd-data)): the collection engines
     select by country and unit, while a sea product is selected by a release, a vertical reference, a format and
     one of an area, a tile or a region; none of their channel kinds is an ERDDAP subset or a pinned ZIP member.
   - B) An own engine `download/sea.py` (chosen) that reuses the shared parts (`fetch` slots and versions,
     `store_file`, `emit_sidecar`, the plan, `transport/zip_range`) and returns the `CollectionReport` on the plan
     track `collection`: no new document, no new track.
2. A cutout of an area.
   - A) The WCS coverage `emodnet__mean`: GeoTIFF Float32 of the elevation only, but always the current release,
     unversioned, so the same request gives another release without notice.
   - B) ERDDAP griddap under the release's id (chosen): NetCDF-3 with every layer, pinned to the release the
     registry names (`bathymetry_dtm_2024`). Its `.geotif` is an 8-bit image and its `license` attribute NOAA's
     boilerplate, so neither is used.
   - C) No cutout, tiles only: 80-261 MB for an area of a few kilometres.
3. A tile: unpacked or converted (C) against the published ZIP as is (chosen).
4. The coastline.
   - A) Release 2024: one ZIP of 2.6 GB whose inner archives are deflated, so no range reads one level.
   - B) Release 2022 (chosen): the stored inner ZIP of one level read out of the release's ZIP by range requests
     (about 190-200 MB per level).
   - C) The OSM-derived coastline: ODbL by its origin although the record says CC BY.
5. The vertical reference of the bathymetry: a default of LAT, a default of MSL, or none.
6. The basin outline: HydroBASINS v1c (its licence forbids distributing it „as a stand-alone product” and binds
   derivatives to an EULA at least as protective), BasinATLAS v1.0 (the same polygons, CC BY 4.0 as a collective
   database with some ODbL columns, global files only), HELCOM's Baltic Sea catchment (non-commercial), JRC CCM2
   (non-commercial without JRC's consent) or others.

**Decision:**

1. **The group `sea`** (`sea download`, `sea list-sources`; `download_sea`, `check_sea`, `validate_sea_request`;
   keyword-only, [ADR-044](../DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions)), two products of EMODnet only (plan decision 14): `bathymetry` (`eu.emodnet.bathymetry`,
   `sea/eu_bathymetry`) and `coastline` (`eu.emodnet.coastline`, `sea/eu_coastline`), both under CC BY 4.0 with
   EMODnet's terms of use as the licence URL. One request writes one file. Engine option 1 B.
2. **Releases pinned in a registry** (`kartograf.sources.sea`: `DTM_RELEASES`, `COASTLINE_RELEASES`). DTM 2024:
   the ERDDAP id, the layers in the order of its DAS, the tile URL
   `https://downloads.emodnet-bathymetry.eu/v12/{tile}_2024.{suffix}.zip`, the 58 European tiles, the files (LAT
   `nc`, `tif`, `asc`; MSL `msl`) and the lines. Coastline 2022: the URL, the ZIP's length and each member's path,
   size and CRC-32; coastline 2024 has a `refusal`. `--version` reads the newest release the registry reads
   without it, as CAMELS-PL ([ADR-062](0062-camels-pl-catchments-and-gauging-stations.md)): the one exception to [ADR-044](../DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions) is extended to these releases, and the sidecar
   names the release read. No request asks EMODnet for a newer release: a new release is a registry row, after its
   layout is checked.
3. **A cutout** (`--bbox` or `--geometry`, option 2 B): the area's envelope in EPSG:4326 snapped out to the edges
   of the grid's cells, one ERDDAP request with every layer, the answer checked to be NetCDF-3 of exactly those
   cells. LAT only and NETCDF only. An area outside 36 W-43 E, 15 N-90 N is refused, and so is one of more than
   10,000,000 cells (about 250 MB at 25 bytes a cell; a whole tile is 240-260 MB of NetCDF), with the tiles the
   area overlaps named in the error.
4. **A tile** (`--tile A1`..`H8`, option 3): the published ZIP as is, LAT with `--format NETCDF|TIFF|ASC`
   (required), MSL with `ASC`. The ZIP is checked to hold its file. The Caribbean tile is left out: another grid
   (70 W to 60 W) with a citation of its own.
5. **The coastline** (`--region europe --vertical-crs LAT|MSL|HAT`, option 4 B): the member of the level read by
   range requests (`transport/zip_range`) and checked against the ZIP length and the member's size and CRC-32
   pinned in the registry, its method stored or deflated and not encrypted (`READ_METHODS`); a difference is a
   `ReleaseLayoutError` (`data_error`, exit 7) and nothing is written. A server that does not answer a range with
   the range is a `DownloadError` `RANGE_UNSUPPORTED`: there is no whole-ZIP fallback (CAMELS-PL's), since the
   whole ZIP is 813 MB for one member of 189-200 MB. Release 2024 is refused with its reason (option 4 A); the
   OSM-derived coastline is not offered (option 4 C).
6. **The vertical reference** (option 5): `--vertical-crs` is required ([ADR-044](../DECISIONS.md#adr-044-unifying-cli-and-api---product---summary-land-cover-soils-and-hsg-functions)), LAT, MSL or HAT by product and
   selection. LAT is EPSG:5861 (EPSG has LAT only as a depth: the sidecar's `extra.vertical_reference` says the
   values are elevations, negative below it), MSL EPSG:5714, HAT EPSG:5872. A cutout is LAT, the reference of the
   ERDDAP grid. For Koga the bathymetry to use is the LAT grid, read knowing that in the Baltic its sources are
   mostly BSCD2000 (about MSL; the per-country list and the Szczecin Lagoon above), whereas the MSL tiles may shift
   such data twice. The note of each reference in `extra.vertical_reference` says so; Kartograf records what the
   sources state and converts nothing.
7. **Store layout.** `sea/eu_bathymetry_<lat|msl>_<netcdf|tiff|asc>/{bbox/<w>_<s>_<e>_<n>.nc | tile/<T>.zip}`
   (the cutout's coordinates are the cell edges, EPSG:4326) and `sea/eu_coastline_<lat|msl|hat>/region/europe.zip`.
   A unit has one slot across releases (no release token in the segment); a version is labelled by the day its
   release was published (`2024-12-31` for DTM 2024, `2023-03-15` for coastline 2022; `label_source="edition"`),
   and a version read from the requested release is used without a request (`extra.release.version`). The
   capability `region_files` of a channel (`unit_slot(region=)`) is new for the coastline.
8. **The transport kind `ERDDAP`** (`TransportKind.ERDDAP`, signal `metadata`: the registry is the signal) for the
   cutout channel.
9. **The sidecar** carries `vertical_crs`, `extra.vertical_reference` `{name, note}`, `extra.release` `{version,
   record, doi, published}`, `extra.source` (the URL; the ERDDAP id, layers and cells of a cutout; the member, CRC
   and `read: range` of a coastline) and `extra.parent_request` for a cutout.
10. **The lines.** Each sidecar's `license.attribution` (and `extra.attribution`, plans, reports and
    `ATTRIBUTION.txt` of a plain write) carries the release's citation and EMODnet's acknowledgement of data
    products, until Nogat DEV §20 has an `emodnet` line (the author's decision; then the line replaces them).
11. **No basin outline** (option 6, dropped for good by the author's decision of 2026-12-10, Nogat plan decision
    15). No code, descriptor or licence of HydroBASINS or any basin product is added.

**Smoke, 2026-12-10.** Drogden cutout 12.55-12.85 E, 55.45-55.65 N: 288 x 192 cells, 1,394,220 B, label
`2024-12-31`. Szczecin Lagoon 13.9-14.8 E, 53.6-54.0 N: 864 x 384 cells, 8,312,364 B. The coastline MSL by range
(20:07-20:08 UTC, 79 s; the `--check` before it planned one position `missing`, label `2023-03-15`):
`sea/eu_coastline_msl/region/europe.zip`, 189,202,822 B, SHA-256
`0406d718a1a398ed059a1a363144e4f17fdcfba475e851516d6e3eff90844591`, the `warning` `download_size` before the
transfer, `extra.source.read` `range`, CRC `18d89959`; the ZIP holds `EMODnet_satellite_coastline_MSL.shp`
(657,580,140 B unpacked) with its `.shx`, `.dbf` and `.prj`, every CRC good. ERDDAP writes the time of the request
into the NetCDF's `history`, so two cutouts of one area differ in those bytes and `--force` makes a new version.

**Consequences:** Koga gets EMODnet's depth of an area as one NetCDF of 1-250 MB, or whole tiles, and the coastline
at one of three levels, each file naming its release, DOI and vertical reference. A cutout is LAT only; MSL comes
only as the 80 MB ESRI ASCII tiles, whose shift in the Baltic Koga has to judge (the German part of the Szczecin
Lagoon needs BSH's datum before the parts are mixed). A new release of the DTM or the coastline is a registry row
(and the cutout's ERDDAP id), with its citation; a new layout of the coastline ZIP is refused until then. Open,
the author's: the `emodnet` line of Nogat DEV §20.
