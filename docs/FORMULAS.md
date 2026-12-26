# Formulas of Kartograf

<!-- Generated from the formula specs by nogat_formulas (CMP-2.6); do not edit. -->

## Tier A

| Formula | Function | Status | Version | Mutation score |
|---|---|---|---|---|
| [USDA soil texture class of clay, sand and silt amounts](#usda_texture) | `kartograf.hydrology.hsg.classify_usda_texture` | referenced | 2 | not measured |
| [Saturated hydraulic conductivity of a USDA texture class](#texture_ksat) | `kartograf.hydrology.hsg._texture_ksat` | referenced | 1 | not measured |
| [Hydrologic soil group of a USDA texture class](#texture_hsg) | `kartograf.hydrology.hsg.texture_to_hsg` | referenced | 2 | not measured |

<a id="usda_texture"></a>
### USDA soil texture class of clay, sand and silt amounts

`kartograf.hydrology.hsg.classify_usda_texture` · family `classification` · formula_version 2 · status **referenced** · mutation score not measured

$$
\mathrm{class} = C \iff \exists j\ \forall (a, b, c, \sim, k) \in T_{C,j}:\ 100\,(a\,m_\mathrm{clay} + b\,m_\mathrm{sand} + c\,m_\mathrm{silt}) \sim k\,(m_\mathrm{clay} + m_\mathrm{sand} + m_\mathrm{silt})
$$

Plain text: `class = the class C of the table usda_texture_classes.csv for which every row (a, b, c, relation, k) of one alternative holds: 100 (a clay + b sand + c silt) relation k (clay + sand + silt)`

**Sources**

- Soil Science Division Staff (2017). Soil Survey Manual. USDA Agriculture Handbook No. 18 (minor amendments February 2018). USDA-NRCS, Washington, DC, ch. 3, 'Definitions of Soil Texture Classes and Subclasses', pp. 122-124 (sands and loamy sands p. 122, sandy loams p. 123, loam to clay p. 124); the textural triangle, Fig. 3-7, p. 125 (open) <https://www.govinfo.gov/content/pkg/GOVPUB-A-PURL-gpo113168/pdf/GOVPUB-A-PURL-gpo113168.pdf>

**Variables**

| Variable | Symbol | Unit | Kind | Physical range | Applicability | Typical range |
|---|---|---|---|---|---|---|
| `clay` | $m_\mathrm{clay}$ | shared unit | real | [0.0, inf), test bound high 10000.0 (ten times the largest amount of the ecosystem's data, 1000 g/kg of SoilGrids; the class depends on the shares only) | unstated | [0.0, 1000.0]: ISRIC - World Soil Information (2026). SoilGrids FAQ, 'Which soil properties are predicted': clay, sand and silt of the fine earth in g/kg, the data of soil hsg: integers 0 to 1000 g/kg |
| `sand` | $m_\mathrm{sand}$ | shared unit | real | [0.0, inf), test bound high 10000.0 (ten times the largest amount of the ecosystem's data, 1000 g/kg of SoilGrids; the class depends on the shares only) | unstated | [0.0, 1000.0]: ISRIC - World Soil Information (2026). SoilGrids FAQ, 'Which soil properties are predicted': clay, sand and silt of the fine earth in g/kg, the data of soil hsg: integers 0 to 1000 g/kg |
| `silt` | $m_\mathrm{silt}$ | shared unit | real | [0.0, inf), test bound high 10000.0 (ten times the largest amount of the ecosystem's data, 1000 g/kg of SoilGrids; the class depends on the shares only) | unstated | [0.0, 1000.0]: ISRIC - World Soil Information (2026). SoilGrids FAQ, 'Which soil properties are predicted': clay, sand and silt of the fine earth in g/kg, the data of soil hsg: integers 0 to 1000 g/kg |

**Constraints**

| Constraint | Class | Condition | Source |
|---|---|---|---|
| `positive_total` | precondition | clay + sand + silt > 0 | Soil Science Division Staff (2017). Soil Survey Manual. USDA Agriculture Handbook No. 18 (minor amendments February 2018). USDA-NRCS, Washington, DC, ch. 3, 'Definitions of Soil Texture Classes and Subclasses', pp. 122-124 (sands and loamy sands p. 122, sandy loams p. 123, loam to clay p. 124); the textural triangle, Fig. 3-7, p. 125 |

**Outputs**

| Output | Unit | Kind | Physical range | Boundary tolerance |
|---|---|---|---|---|
| `texture_class` | - | choice | – | 4 ulp of the bound |

**Conventions (CMP-2.3)**

- amounts in any unit the three share (percent, g/kg), compared with their total: the class depends on the shares of clay + sand + silt only, which need not be 100 % (organic matter and gravel are outside the fine earth)
- USDA separates: sand 0.05 to 2 mm, silt 0.002 to 0.05 mm, clay below 0.002 mm (the PTG 2008 Polish classes use the same limits); the twelve classes cover every composition of the triangle, so no amount has an applicability range (unstated)
- 'X to less than Y percent' is X <= share < Y, 'more than X' is > X, 'X or more' is >= X, 'X or less' is <= X, 'more than 20 to 45 percent sand' (clay loam) is 20 < sand <= 45, as the Manual words each class
- the sand ranges the Manual also gives in words, sands 'more than 85 percent sand' and loamy sands 'between 70 and 90 percent sand', are implied by their other inequalities (silt + 1.5 clay < 15 gives sand > 85; silt + 1.5 clay >= 15 and silt + 2 clay < 30 give 70 < sand <= 90) and are not rows of the table
- float64 throughout, the amounts scaled by one power of two first; a share within 2**-48 of a class limit is on the limit, so a decimal such as 5.4 % is classified as it is written and not by the rounding of its binary value; exact for integer amounts (total below 10**11); where two classes hold at a corner the first in the table's order is taken
- version 1 took no share as equal to a limit it missed by rounding: of the compositions in tenths of a percent, 42 in 501,501 had the class of the other side
- a zero total has no texture and is refused (precondition positive_total); in a raster a cell of three zeros, a nodata value, NaN or infinity has no group, and a negative amount in another cell is refused
- Kartograf takes loam where rounding at a corner lets no class hold, and has no wider tolerance for float32

**Assumptions**

- the amounts are of the fine earth (< 2 mm) of a mineral soil; the Manual's subclasses by sand size (coarse sand, fine sandy loam, ...) are not given

**Validation:** none: the classes are defined by the Manual, not fitted to observations

**Notices:** none

**Numerical traps (CMP-6.6)**

- `class_limit`: tests/unit/test_soil_formulas.py::test_every_composition_in_whole_numbers_has_the_class_of_the_table: every integer composition in percent and in g/kg, those on a limit and one g/kg beyond among them, and the latter in decimals
- `gap_propagation`: tests/unit/test_soil_formulas.py::test_a_gap_gets_no_group: a cell of three zeros, a nodata value, NaN or infinity

**Properties (CMP-6.5)**

- units: homogeneous
- scaling `shared_unit`: inputs times 2^e (`clay` e = 1.0, `sand` e = 1.0, `silt` e = 1.0) give outputs times 2^e (none)
- limit `unit_free`: multiplying the three amounts by one positive factor (10 from percent to g/kg, 1000, 3, a power of two) leaves the class unchanged, also on the limits of the classes

**Reference cases (CMP-6.1)**

- `tests/fixtures/hydrolog/texture-cases.json`

**Oracles (CMP-6.2 to CMP-6.4)**

- exact: Hydrolog's table of the Manual's limits evaluated in whole numbers, on all 5,151 integer percent and 501,501 integer g/kg compositions (`tests/unit/test_soil_formulas.py::test_every_composition_in_whole_numbers_has_the_class_of_the_table`)

**Tables (CMP-2.5)**

- `src/kartograf/_data/usda_texture_classes.csv` sha256 `b957a339f36ec7c0ee82ec1f25e286e401f26afeffa85dcccca24f9a4e61c381`: Soil Science Division Staff (2017). Soil Survey Manual. USDA Agriculture Handbook No. 18 (minor amendments February 2018). USDA-NRCS, Washington, DC, ch. 3, 'Definitions of Soil Texture Classes and Subclasses', pp. 122-124 (sands and loamy sands p. 122, sandy loams p. 123, loam to clay p. 124); the textural triangle, Fig. 3-7, p. 125; transcriptions compared in `tests/fixtures/hydrolog/usda_texture_classes.csv, the table of its home, Hydrolog, whose tests/oracles/ has the two transcriptions; compared with the data file by tests/unit/test_soil_formulas.py`

**Tests by class (CMP §6):** reference cases (CMP-6.1); oracles (CMP-6.2); generated ranges and types (CMP-6.5); properties (CMP-6.5); numerical traps (CMP-6.6).

<a id="texture_ksat"></a>
### Saturated hydraulic conductivity of a USDA texture class

`kartograf.hydrology.hsg._texture_ksat` · family `classification` · formula_version 1 · status **referenced** · mutation score not measured

$$
K_\mathrm{sat} = K(\mathrm{class})
$$

Plain text: `Ksat = K(texture class), K the table rawls_1982_ksat.csv, silt as silt loam`

**Sources**

- Rawls, W. J., Brakensiek, D. L. and Saxton, K. E. (1982). Estimation of soil water properties. Transactions of the ASAE 25(5): 1316-1320, 1328, Table 2: saturated hydraulic conductivity of eleven texture classes (no silt) (author-provided)
- MassDEP (2008). Massachusetts Stormwater Handbook, Volume 3: Documenting Compliance with the Massachusetts Stormwater Management Standards, Chapter 1, table 2.3.3, '1982 Rawls Rates', p. 22: the values of Rawls et al. (1982) in in/h, two decimals (open) <https://www.ipswichma.gov/DocumentCenter/View/2732/DEP-Stormwater-Manual---vol-3-chapter-1>

**Variables**

| Variable | Symbol | Unit | Kind | Physical range | Applicability | Typical range |
|---|---|---|---|---|---|---|
| `texture_class` | $\mathrm{class}$ | - | choice of sand, loamy_sand, sandy_loam, loam, silt_loam, silt, sandy_clay_loam, clay_loam, silty_clay_loam, sandy_clay, silty_clay, clay | – | – | – |

**Outputs**

| Output | Unit | Kind | Physical range | Boundary tolerance |
|---|---|---|---|---|
| `ksat` | cm/h | real | (0.0, inf) | 4 ulp of the bound |

**Conventions (CMP-2.3)**

- silt, which has no value in Rawls et al. (1982), takes that of silt loam, the class with which it shares its group
- used for the order of the layers of a profile alone: the lowest value is the limiting layer, the shallowest of equal ones; no result has the value

**Assumptions**

- one value for a class: no organic matter, bulk density or structure (ADR-061 has the alternative of Saxton and Rawls, 2006)

**Validation:** none in the sources read: Table 2 gives one value for a class

**Notices:** none

**Numerical traps (CMP-6.6)**

None applies: a lookup of a categorical key: no numeric class limit and no series

**Properties (CMP-6.5)**

- units: unit_specific
- limit `falls_from_sand_to_clay`: no two of the eleven classes have one value, and it falls in the order sand, loamy sand, sandy loam, loam, silt loam, sandy clay loam, clay loam, silty clay loam, sandy clay, silty clay, clay
- limit `silt_as_silt_loam`: silt has the value of silt loam

**Reference cases (CMP-6.1)**

- `tests/fixtures/formulas/ksat-cases.json`

**Oracles (CMP-6.2 to CMP-6.4)**

None.

**Tables (CMP-2.5)**

- `src/kartograf/_data/rawls_1982_ksat.csv` sha256 `975f262bf14e55d362524ba1ed20e2e64d07ca5cfabdb39ca1b09270a55915d6`: Rawls, W. J., Brakensiek, D. L. and Saxton, K. E. (1982). Estimation of soil water properties. Transactions of the ASAE 25(5): 1316-1320, 1328, Table 2: saturated hydraulic conductivity of eleven texture classes (no silt); transcriptions compared in `tests/fixtures/formulas/ksat-cases.json, the same values in in/h typed from MassDEP (2008), table 2.3.3; each agrees within half of its last printed digit (tests/unit/test_soil_formulas.py)`

**Tests by class (CMP §6):** reference cases (CMP-6.1); generated ranges and types (CMP-6.5); properties (CMP-6.5).

<a id="texture_hsg"></a>
### Hydrologic soil group of a USDA texture class

`kartograf.hydrology.hsg.texture_to_hsg` · family `classification` · formula_version 2 · status **referenced** · mutation score not measured

$$
\mathrm{HSG} = G(\mathrm{class})
$$

Plain text: `HSG = G(texture class), G the table texture_hsg.csv: the group that NEH 630 ch. 7, table 7-1, gives the saturated hydraulic conductivity of the class in a soil deeper than 100 cm to rock and water, silt as silt loam`

**Sources**

- USDA-NRCS (2009). National Engineering Handbook, Part 630 Hydrology, Chapter 7: Hydrologic Soil Groups (210-VI-NEH, January 2009), table 7-1, p. 7-4: the groups by the saturated hydraulic conductivity of the least transmissive layer; p. 7-2: the textures groups A to D 'typically' have, group B 'loamy sand or sandy loam', group C 'loam, silt loam, sandy clay loam, clay loam, and silty clay loam'; loam, silt loam or silt may be B 'if they are well aggregated, of low bulk density, or contain greater than 35 percent rock fragments' (open) <https://www.hydrocad.net/neh/630ch7.pdf>
- USDA-SCS (1986). Urban Hydrology for Small Watersheds, Technical Release 55, 2nd ed. (210-VI-TR-55, June 1986), appendix A, p. A-1, 'Disturbed soil profiles': HSG by soil texture, after Brakensiek and Rawls (1983) (open) <https://www.hydrocad.net/pdf/TR-55%20Manual.pdf>
- Rawls, W. J., Brakensiek, D. L. and Saxton, K. E. (1982). Estimation of soil water properties. Transactions of the ASAE 25(5): 1316-1320, 1328, Table 2: saturated hydraulic conductivity of eleven texture classes (no silt) (author-provided)

**Variables**

| Variable | Symbol | Unit | Kind | Physical range | Applicability | Typical range |
|---|---|---|---|---|---|---|
| `texture_class` | $\mathrm{class}$ | - | choice of sand, loamy_sand, sandy_loam, loam, silt_loam, silt, sandy_clay_loam, clay_loam, silty_clay_loam, sandy_clay, silty_clay, clay | – | – | – |

**Outputs**

| Output | Unit | Kind | Physical range | Boundary tolerance |
|---|---|---|---|---|
| `hsg` | - | choice | – | 4 ulp of the bound |

**Conventions (CMP-2.3)**

- the limits of NEH 630 ch. 7, table 7-1, for a soil deeper than 100 cm to a water impermeable layer and to a water table: A above 10, B above 4.0 to 10, C above 0.40 to 4.0, D to 0.40 um/s, applied to the Ksat of the class (Rawls et al. 1982)
- silt, which has no Ksat in Rawls et al. (1982) and no group in TR-55, takes the group of silt loam
- TR-55 appendix A, for disturbed profiles, has the same group for six classes; it differs for sandy loam (A, here B), loam and silt loam (B, here C), a stricter group here, and for clay loam and silty clay loam (D, here C), a milder one
- loamy sand is A, as in TR-55: NEH 630 ch. 7 p. 7-2 names it as typical of group B, but by its table 7-1 the Ksat of loamy sand is A in a soil deeper than 100 cm to rock and water, and B only with a layer or a water table above that depth
- version 1 (Kartograf up to 0.14.1) had loam and silt loam in B, as TR-55, and silt with them (ADR-025, erratum 3)
- Kartograf gives the group of the least permeable of the layers from 0 to 100 cm (spec texture_ksat), the 'least transmissive layer' of table 7-1, or, when one depth is asked for, of that layer alone, whatever lies under it

**Assumptions**

- the group of a texture alone: no water table, impermeable layer, rock fragments, bulk density or structure (NEH 630 ch. 7, table 7-1); a well aggregated loam, silt loam or silt may be B (p. 7-2)

**Validation:** none stated: NEH 630 ch. 7 gives limits of conductivity and typical textures, not a fit; TR-55 derives its texture groups from Brakensiek and Rawls (1983) for disturbed profiles

**Notices:** none

**Numerical traps (CMP-6.6)**

None applies: a lookup of a categorical key: no numeric class limit and no series

**Properties (CMP-6.5)**

- units: unit_specific
- limit `not_milder_as_ksat_falls`: along the classes in the order of falling saturated hydraulic conductivity of Rawls et al. (1982), sand, loamy sand, sandy loam, loam, silt loam, sandy clay loam, clay loam, silty clay loam, sandy clay, silty clay, clay, the group never gets milder (NEH 630 ch. 7 assigns the groups by falling Ksat; silt has no value)

**Reference cases (CMP-6.1)**

- `tests/fixtures/hydrolog/hsg-cases.json`

**Oracles (CMP-6.2 to CMP-6.4)**

- algorithm: the limits of NEH 630 table 7-1 applied to the conductivity of each class (spec texture_ksat) (`tests/unit/test_soil_formulas.py::test_every_group_is_that_of_neh_630_table_7_1_for_the_ksat_of_the_class`)

**Tables (CMP-2.5)**

- `src/kartograf/_data/texture_hsg.csv` sha256 `bb89ea10bebba5b1368cb60d58e7bf0645c47c39e7711b41da68e1e1a13e8f7e`: USDA-NRCS (2009). National Engineering Handbook, Part 630 Hydrology, Chapter 7: Hydrologic Soil Groups (210-VI-NEH, January 2009), table 7-1, p. 7-4: the groups by the saturated hydraulic conductivity of the least transmissive layer; p. 7-2: the textures groups A to D 'typically' have, group B 'loamy sand or sandy loam', group C 'loam, silt loam, sandy clay loam, clay loam, and silty clay loam'; loam, silt loam or silt may be B 'if they are well aggregated, of low bulk density, or contain greater than 35 percent rock fragments'; transcriptions compared in `tests/fixtures/hydrolog/texture_hsg.csv, the table of its home, Hydrolog, whose tests/oracles/ has the transcriptions; compared with the data file by tests/unit/test_texture_table.py`

**Tests by class (CMP §6):** reference cases (CMP-6.1); oracles (CMP-6.2); generated ranges and types (CMP-6.5); properties (CMP-6.5).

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
| `soilgrids_fractions` | `kartograf.hydrology.hsg._classify_hsg` | Hydrologic soil group of a cell from its clay, sand and silt | – | Day: none; Gaps: 0 in all three, the nodata tag of a file or NaN in one of them: group 0; a negative value in another cell is refused; Sums: the integers in g/kg as they are; a share is taken of the sum of the three, so no unit is converted and nothing is rounded; Order: of several layers the one of the lowest conductivity, the shallowest of equal ones; a gap in one layer is a gap | Kartograf, ADR-025 and ADR-061, the texture and the layers |
| `cell_area` | `kartograf.hydrology.areas.cell_areas` | Area of a cell on the ellipsoid of its system [m2] | – | Day: none; Gaps: a gap has an area too, reported apart; Sums: in degrees the area between the meridians and parallels of the cell; on a plane its area over the areal scale of the projection there; Order: none | Kartograf, ADR-068, true areas |

## Delegated computations (CMP-1.2)

| Computation | Library | Versions | Smoke case | Test |
|---|---|---|---|---|
| Change of a horizontal system | pyproj (PROJ) | pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1) | 52 deg N on the central meridian of EPSG:2180: easting 500000 m, northing from the arc of the meridian, within 1 mm | `tests/unit/test_cmp.py::test_pyproj_puts_a_point_where_the_meridian_arc_says` |
| Change of a system of heights | pyproj (PROJ) | pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1) | the control case cuzk_heights: Bpv to EVRF2007 by the parameters of EPSG, within 1 mm | `tests/unit/test_cmp.py::test_a_piece_of_a_provider_s_file_gives_the_expected_result` |
| Area of a polygon on the ellipsoid | pyproj.Geod (GeographicLib) | pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1) | the control case cell_area: a cell of SoilGrids by the closed formula of the zone between two parallels, within 1e-6 | `tests/unit/test_cmp.py::test_a_piece_of_a_provider_s_file_gives_the_expected_result` |
| Resampling of a grid to another system | rasterio (GDAL warp, bilinear) | rasterio>=1.3 (1.5.2 locked, GDAL 3.12.2) | an inclined plane of EPSG:2180 on a grid of EPSG:5514 keeps its heights, within 5 mm | `tests/unit/test_cmp.py::test_gdal_keeps_an_inclined_plane` |
| Cells inside an outline | rasterio.features (GDAL rasterize) | rasterio>=1.3 (1.5.2 locked, GDAL 3.12.2) | the control case pl_land_mask: a cell belongs to the outline that holds its centre | `tests/unit/test_cmp.py::test_a_piece_of_a_provider_s_file_gives_the_expected_result` |
