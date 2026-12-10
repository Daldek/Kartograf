# EMODnet: a cutout of ERDDAP, two tiles and the coastline ZIP of 2022 (2026-12-10)

Recorded on 2026-12-10 with `requests` and the session of
`kartograf.transport.http.make_gugik_session` from EMODnet's public addresses, without an
account (ADR-067). Each `.headers.json` holds the URL, the status and the headers of the answer
that describe the file.

| File | Request | Answer |
|---|---|---|
| `erddap_cutout_4x3.nc` | `GET` of the `url` of its `.headers.json`: the URL `download_sea` builds for `bbox` 12.7001, 55.5501, 12.7039, 55.5529 (EPSG:4326, off Drogden, LAT): every layer of the grid `bathymetry_dtm_2024` over the 4 x 3 cells of 1/960 degree between the cell edges 12.7 and 12.704166667 E, 55.55 and 55.553125 N | 200, `application/x-netcdf`, gzip and chunked (no `Content-Length`); 8,336 B kept decoded: NetCDF-3 classic (`CDF\x01`), dimensions `latitude` 3 and `longitude` 4, the seven variables of the DTM, `elevation` -8.36 to -10.22 m |
| `tile_d5_nc.headers.json` | `HEAD https://downloads.emodnet-bathymetry.eu/v12/D5_2024.nc.zip` with `Accept-Encoding: identity` | 200, `application/zip`, 242,049,435 B, `ETag`, `Last-Modified`; its central directory (read by range requests, not kept) holds one member, `D5_2024.nc`, deflated |
| `tile_d6_msl.headers.json` | `HEAD https://downloads.emodnet-bathymetry.eu/v12/D6_2024.msl.zip` with `Accept-Encoding: identity` | 200, `application/zip`, 80,184,983 B, `ETag`, `Last-Modified`; one member, `D6_MSL_2024.asc`, deflated |
| `coastline_2022_tail.bin` | `GET https://downloads.emodnet-bathymetry.eu/v11/EMODnet_Bathymetry_2022_coastlines.zip` with `Range: bytes=812963544-812964073`, the span a `Range: bytes=-4096` showed to hold the directory | 206, `binary/octet-stream`, `Content-Range: bytes 812963544-812964073/812964074`, 530 B: the central directory (508 B, 6 entries) and the end record (22 B, no comment); no ZIP64 records |

The six members of the directory, in its order:

| Member | Method | Size (B) | CRC-32 |
|---|---|---|---|
| `caribbean_2020_OSM.zip` | stored | 3,133,247 | `f36e9f01` |
| `Disclaimer_SD_Coastlines.pdf` | deflated | 1,453,710 (1,440,130 packed) | `905f189e` |
| `Europe_2022_satellite_coastline_HAT.zip` | stored | 190,548,863 | `a6774da7` |
| `Europe_2022_satellite_coastline_LAT.zip` | stored | 199,598,963 | `870c762b` |
| `Europe_2022_satellite_coastline_MSL.zip` | stored | 189,202,822 | `18d89959` |
| `Europe_coastline_2020_OSM.zip` | stored | 229,039,143 | `1ed9edfe` |

`tests/support/sea.py` (`EmodnetServer`) answers from these files: the NetCDF for the URL of
the cutout (decoded, so without its `Content-Encoding`), the recorded `HEAD` of a tile (its real
size) and, for its `GET`, a small ZIP of the recorded member built in the test
(`tests/support/fake_packages.py::zip_bytes`), and the tail as the last bytes of a file of
812,964,074 B whose other bytes are zeros (a range request reads the directory, no test reads
the members). A level of the coastline is read out of a small stand-in ZIP with the names and
methods of the recorded directory, the release re-pinned to its length, sizes and CRCs for one
test (`use_coastline`). Tests: `tests/integration/test_sea.py`, `tests/unit/test_sea_request.py`
(the URL of the cutout), `tests/contract/test_parity_sea.py`.
