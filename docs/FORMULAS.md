# Formulas of Kartograf

<!-- Generated from the formula specs by nogat_formulas (CMP-2.6); do not edit. -->

## Tier A

| Formula | Function | Status | Version | Mutation score |
|---|---|---|---|---|

## Tier B

| Formula | Function | Definition | Constants | Convention | Source |
|---|---|---|---|---|---|
| `gugik_grid_coverage` | `kartograf.download.campaigns.measure_coverage` | Share of the cells of a sheet of NMT or NMPT that have a height | missing_height = -9999.0 m (GDAL documentation, AAIGrid: Arc/Info ASCII Grid, the header of the file) | Day: that of the flight, see gugik_newest_flight; Gaps: the NODATA_value of the header, -9999 without one; in a GeoTIFF its nodata tag or alpha band; Sums: cells with a value over all cells of the header, to 4 decimal places; Order: none | GDAL documentation, AAIGrid: Arc/Info ASCII Grid, the header of the file |
| `gugik_cell_size` | `kartograf.download.campaigns._cell_size` | Cell size of a grid of GUGiK, from its header [m] | – | Day: none; Gaps: none; Sums: metres as written, along x and y; the size may differ from that of the index by 1 mm, a larger difference refuses the file; Order: dx and dy before cellsize; the file before the index | GDAL documentation, AAIGrid: Arc/Info ASCII Grid, the header of the file |
| `gugik_resolution` | `kartograf.providers.pl.skorowidz.metres` | Resolution of a sheet or a mean error, from the index [m] | – | Day: none; Gaps: an empty field or another text is no value; Sums: a number in metres, with a decimal point or comma, with or without m; Order: none | GUGiK, sheet indexes of the terrain and surface models (WFS), the fields aktualnosc, dt_pzgik, char_przestrz and url |
| `gugik_newest_flight` | `kartograf.providers.pl.skorowidz.select_sheet_record` | The flight that gives a sheet when the index has several | – | Day: the date of the flight (aktualnosc), kept as the text of the index; GUGiK names no zone; Gaps: a record without a system or a resolution is passed over; Sums: none; Order: among the records of the system, resolution and format asked for: the latest flight, then the latest date of the archive (dt_pzgik), then the last address by its text | Kartograf, ADR-028, the choice of a campaign |
| `pl_land_mask` | `kartograf.providers.pl.prg.LandMask.apply` | Heights of a cutout of NMT or NMPT outside the land of Poland | – | Day: none; Gaps: the service writes 0 both abroad and at a height of 0 m; a cell whose centre is off the land of PRG becomes -9999, a 0 on land stays a height; Sums: none; Order: the boundary of PRG before the value of the service; the sea (W02, W03) before the country (A00), which holds it | Kartograf, ADR-035, the land mask |
| `cuzk_heights` | `kartograf.providers.cuzk.raster.CuzkRasterProvider._apply_vertical_shift` | Heights of the Czech terrain and surface models in EVRF2007 [m] | – | Day: none; Gaps: the nodata tag of the file, -9999 without one; it is not shifted; Sums: the height in Bpv plus the offset at the centre of the cell: 0.13 m and an inclination in latitude; Order: none | EPSG Geodetic Parameter Dataset, Baltic 1957 height to EVRF2007 height (1), vertical offset 0.13 m, inclination in latitude 0.026 arc-second, evaluation point 49 deg 55 min N, 15 deg 15 min E |
| `soilgrids_units` | `kartograf.providers.soilgrids.SoilUnits.to_extra` | Unit of the integers of a SoilGrids file, and the usual unit | – | Day: none; Gaps: 0 where the land has no soil; Sums: the file keeps the integers of ISRIC, the sidecar has the units and the divisor; Order: none | ISRIC, SoilGrids 2.0: frequently asked questions, the table of mapped units and conversion factors |
| `soilgrids_fractions` | `kartograf.hydrology.hsg._classify_hsg` | Hydrologic soil group of a cell from its clay, sand and silt | – | Day: none; Gaps: 0 in all three, the nodata tag of a file or NaN in one of them: group 0; Sums: the integers in g/kg as they are; a share is taken of the sum of the three, so no unit is converted and nothing is rounded; Order: of several layers the one of the lowest conductivity, the shallowest of equal ones; a gap in one layer is a gap | Kartograf, ADR-025 and ADR-061, the texture and the layers |
| `cell_area` | `kartograf.hydrology.areas.cell_areas` | Area of a cell on the ellipsoid of its system [m2] | – | Day: none; Gaps: a gap has an area too, reported apart; Sums: in degrees the area between the meridians and parallels of the cell; on a plane its area over the areal scale of the projection there; Order: none | Kartograf, ADR-068, true areas |

## Delegated computations (CMP-1.2)

| Computation | Library | Versions | Smoke case | Test |
|---|---|---|---|---|
| Change of a horizontal system | pyproj (PROJ) | pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1) | 52 deg N on the central meridian of EPSG:2180: easting 500000 m, northing from the arc of the meridian, within 1 mm | `tests/unit/test_cmp.py::test_pyproj_puts_a_point_where_the_meridian_arc_says` |
| Change of a system of heights | pyproj (PROJ) | pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1) | the control case cuzk_heights: Bpv to EVRF2007 by the parameters of EPSG, within 1 mm | `tests/unit/test_cmp.py::test_a_piece_of_a_provider_s_file_gives_the_expected_result` |
| Area of a polygon on the ellipsoid | pyproj.Geod (GeographicLib) | pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1) | the control case cell_area: a cell of SoilGrids by the closed formula of the zone between two parallels, within 1e-6 | `tests/unit/test_cmp.py::test_a_piece_of_a_provider_s_file_gives_the_expected_result` |
| Resampling of a grid to another system | rasterio (GDAL warp, bilinear) | rasterio>=1.3 (1.5.2 locked, GDAL 3.12.2) | an inclined plane of EPSG:2180 on a grid of EPSG:5514 keeps its heights, within 5 mm | `tests/unit/test_cmp.py::test_gdal_keeps_an_inclined_plane` |
| Cells inside an outline | rasterio.features (GDAL rasterize) | rasterio>=1.3 (1.5.2 locked, GDAL 3.12.2) | the control case pl_land_mask: a cell belongs to the outline that holds its centre | `tests/unit/test_cmp.py::test_a_piece_of_a_provider_s_file_gives_the_expected_result` |
