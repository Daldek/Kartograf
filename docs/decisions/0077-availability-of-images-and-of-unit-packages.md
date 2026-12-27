# ADR-077: Availability of the orthophoto and of the packages of a unit

**Date:** 2026-12-25
**Status:** Accepted
**Amends:** [ADR-041](../DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report) (the report is no longer of elevation alone), [ADR-047](../DECISIONS.md#adr-047-sheet-and-campaign-details-in-the-availability-report-kd-1-kd-2) (three more fields of a combination)
**Standard:** Nogat DEV-10.1 (offline tests), AGI-1.3 (a plan without effects)

**Context:** `elevation availability` says before a download which years, grids and heights an area has. Nothing said it of
the orthophoto, nor of the packages of a county: BDOT10k with its archive, BDOO, 3D buildings and trees. A user had to try years.
Read on 2026-12-25:

- The orthophoto has a WFS index with 49 yearly types (1957-2026). A record has its pixel and its colour (RGB, CIR, B/W);
  one year may have several of both for a sheet. It has no heights.
- True and oblique orthophotos and the intensity images have a WMS index only. ČÚZK publishes the newest orthophoto, without
  years.
- The packages of units have no index. Their URLs follow templates, which the registry has. A `HEAD` gives the size and
  the date, 404 says there is no package. A county of trees may have 8.6 GB.

**Options considered:**
- (a) A document of its own for images and for packages. A consumer would read three shapes of one answer - rejected.
- (b) `kartograf-availability/1` for all, with fields added at its end (chosen).
- (c) One function for sheets and units. The area of a unit is a TERYT code and its combinations have no land mask;
  half of the arguments would exclude the other half - rejected for a second function with the same answer.
- (d) A list of the packages kept in Kartograf. It would be wrong the day GUGiK adds a year - rejected.

**Decision:**
1. **Commands.** `imagery availability` (`orto`, PL) calls `check_availability`; `landcover availability` (`bdot10k`, `bdoo`) and
   `models3d availability` (`buildings`, `trees`) call `check_unit_availability`.
2. **Fields.** `vertical_crs` may be `null`: data without heights. New at the end: `color`, `lod` and `segment`, the store segment a
   download writes into, for every combination, so that a store finds its files without a table of its own.
3. **Orthophoto.** A combination is a year, a sheet system, a pixel and a colour. `complete`, `full_m2` and the campaigns are
   those of ADR-041 and ADR-047.
4. **A hint is a promise.** `download_hint` is empty when no command downloads exactly the combination: CIR and B/W (`imagery
   download` fetches RGB), a PL-1992 sheet of a coarser cut than 1:10 000, a pixel for which the same year has a newer
   record of a sheet. The report still shows the combination.
5. **Units.** One `HEAD` per unit, release and format, at most 100 in a report; more are refused before the first one, with
   the numbers and what to narrow. `sheets_full` are the TERYT codes with a package, `sheets_missing` those without. Any other
   answer than 200 or 404 is an error, never "no package". The areas come from the outlines of PRG, simplified to 10 m.
6. **The current BDOT10k** has no year: `year` is `null`. It is newer than every year, so years without an end (`2023-`) hold
   it; one year or a last year leaves it out.
7. **CORINE** has fixed years for the whole country, so there is nothing to ask.

**Consequences:**
- A reader that takes `vertical_crs` for a string has to take `null`, but only if it asks for the new products.
- `elevation availability` answers as before, with the three new fields (`color` and `lod` are `null`).
- A plan and a report ask the same file server; the `HEAD` answers are kept in the metadata cache for the life of its records.

**Amendment 1 (2026-12-26, a complete year that a download refuses):** `complete` asks whether the land of the area lies in
full sheets, and a download of one year refuses an area when it leaves out a sheet that another year has, also one of the
sea or abroad. On the coast and at the border a year could be complete and refused.

- A combination has `sheets_other_years`, at the end of its fields: the sheets other years have and it does not. An empty list
  and `complete` together say that the year can be downloaded for the whole area.
- For LAZ the list comes from the rule of the download itself (`uncovered_tiles`, which both use), not from the codes: a
  tile of another scale or sheet system may cover the place. A test compares the list with what the plan of each year refuses.
- `complete` keeps its meaning. Rejected: to count every tile in it, since a year of the coast would never be complete, and
  a list of tiles without land, which does not say whether the year has them.
- The hint of a LAZ year with such sheets is empty (decision 4: a hint is a promise), and the last line of the report proposes the newest
  complete combination that has a hint. An archive is downloaded by the sheets of its year, so its hint stays.

**Amendment 2 (2026-12-26, a form that offers an image which is refused):** a combination has `cutout_refused`: whether one image of
the area (`--cutout`) in its product and height system is expected to be refused, because the newest flight has a coarser grid than 1 m
([ADR-035](../DECISIONS.md#adr-035-pl-cutouts-from-gugik-wcs-with-a-prg-land-mask) erratum 5). The image is of the newest flight whatever
the year of the row, so all the rows of a height system have one value. `false` is no promise, and `null` says that there is no such image or
that the years asked for leave out newer flights. Rejected: a list of images beside `combinations`, a second table for one bit.
