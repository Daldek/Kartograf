# ADR-079: Sheets published only as points are written as grids

**Date:** 2026-12-27
**Status:** Accepted; amends [ADR-041](../DECISIONS.md#adr-041-product-variant-registry-wfs-sheet-index-for-nmtnmpt-and-availability-report) (a request of grids takes ASC records only)
**Standard:** Nogat: DEV-20.18 (a file whose bytes are not the published ones is processed), DAT-9.2 (the store before the network)

**Context:** The index of the NMT 5 m (EVRF2007, PL-1992) has 54,131 sheets with an `ARC/INFO ASCII GRID` record. For another
787, all flights of 2018-2020, GUGiK published the grid only as `ASCII XYZ GRID`: a ZIP with one file of `X Y Z` lines. A
request of the 5 m grid said that there is no data for them, and a program that reads the store had a hole there. The
points are the centres of the cells of the same grid (multiples of 5 m) in any order, without a line for a cell that has
no height, so GDAL reads few of the files as they are. No sheet has an XYZ flight newer than its newest ASC grid.

**Options considered:**
- (a) Each reader of the store learns to read the archives. The same conversion in several programs, and another segment
  to look into - rejected.
- (b) A command that converts the archives of the store. The caller has to know which sheets need it and to run three
  commands; the plan, the year bounds, the report of missing sheets and the command that selects a stored version again
  would all have to learn of a second way to a sheet - rejected.
- (c) The download takes the points when the sheet has no grid (chosen).

**Decision:**
1. A sheet of `pl.gugik.nmt_5m` for which the index has no ASC record is taken from its `ASCII XYZ GRID` records
   (`SkorowidzQuery.fallback`, `GugikProvider.is_point_list`). One ASC record of any year is enough for the points not to be
   used: a built sheet never stands in place of a grid of GUGiK. A grid published later wins with a newer flight
   and with the same one: `extra.campaign.pzgik_date` of a built sheet is `null`, which sorts below any date
   (`extra.source` keeps it), and a built version is never taken for the grid of its flight. `--upgrade` downloads it.
2. `transport/xyz_grid.py` writes the grid: the cells of the points, each height with the digits of the file, nodata
   `-9999` where there is no point. Nothing is interpolated or rounded. The cell size is the spacing of the points, so
   the checks of a downloaded grid (extent, cell size, a sheet without heights, coverage of a flight that is not full)
   apply unchanged. Points off one square grid, two heights of one cell, a line that is not three numbers and an archive
   of more than one file are an error, and nothing is written.
3. The archive is read from the store when it holds the version of this flight (`nmt/pl_1992_xyz_5m_evrf2007`,
   `--format XYZ`) and its SHA-256 is the one of the sidecar; else it is downloaded and not kept.
4. The sheet is a version of the segment of the grids, with the label of its flight. Its sidecar has the index record
   (`extra.source`, `format` `ASCII XYZ GRID`), `extra.derived` `asc_from_xyz`, `extra.computation_version` and
   `extra.source_files` (name, SHA-256 and label of the archive), and the attribution of processed data. In a plan its
   `fetch` is `null` with `fetch_reason` `built`. The notice `sheet_from_points` names each sheet written so.
5. Only the 5 m grid: its files were compared with the grids of the store. Other variants are added to
   `_GRIDS_FROM_POINTS` after the same comparison.

**Consequences:**
- A reader of the store sees one more sheet of the segment it reads and needs no change.
- A cell without a point is nodata, as in a grid of GUGiK: a gap is not refused, and the coverage of a flight declared
  full is not measured.
- `elevation availability` reports what GUGiK published, so these flights stay rows of the format `XYZ`, and a row of
  the grids still counts their sheets as missing.
- An answer "no data" of an earlier version may be kept in the metadata cache for up to seven days; `--force` asks again.
