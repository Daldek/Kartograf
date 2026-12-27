"""An ``ASCII XYZ GRID`` archive of GUGiK written as an AAIGrid (ADR-079).

GUGiK published some grids of 2018-2020 only as a list of points: a ZIP with one
file of ``X Y Z`` lines, the centres of the cells in EPSG:2180, in any order and
without a line for a cell that has no height. The grid here has the same cells and
the same heights, each written as in the file of GUGiK; a cell without a point is
nodata. Nothing is interpolated, moved or rounded.
"""

import zipfile
import zlib
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from kartograf.exceptions import DownloadError
from kartograf.messages import message, reason

# ``extra.computation_version`` of a grid written here; rises when the same points give
# another file (ADR-069).
CONVERSION_VERSION = 1

NODATA = "-9999"

# Coordinates are read to a millimetre, as the cell size of a grid is compared.
_TOLERANCE_M = 0.001
# Rows or columns of one sheet: far above a 1 m sheet (2,400), so a point written far
# away from the others is refused, not given a grid of the memory of the host.
_MAX_CELLS = 20_000


def write_asc_from_xyz(archive: Path, target: Path) -> None:
    """Write the points of the ZIP ``archive`` as the AAIGrid ``target``.

    The cell size is the spacing the points have, not the one of an index record: the
    checks of a downloaded grid (``verify_cell_size``, ``verify_sheet_extent``) read it
    from the header like that of any other file.

    Raises
    ------
    DownloadError
        The archive is damaged or holds no single file, a line is not three finite
        numbers, the points lie on no square grid, or two of them give one cell
        different heights.
    """
    name = archive.name
    fields = _member(archive).split()
    try:
        if not fields or len(fields) % 3:
            raise ValueError(message("campaigns.xyz_not_three_columns"))
        table = np.array(fields).reshape(-1, 3)
        numbers = table.astype(np.float64)
        if not np.isfinite(numbers).all():
            raise ValueError(message("campaigns.xyz_not_finite"))
    except ValueError as e:
        raise DownloadError(
            message("campaigns.xyz_unreadable", name=name, error=reason(e))
        ) from e
    x, y = numbers[:, 0], numbers[:, 1]
    cell = min(_spacing(x), _spacing(y))
    if not np.isfinite(cell):
        raise DownloadError(message("campaigns.xyz_not_a_grid", name=name))
    column, row = _cells(x - x.min(), cell), _cells(y.max() - y, cell)
    if column is None or row is None:
        raise DownloadError(message("campaigns.xyz_not_a_grid", name=name))

    heights = table[:, 2]
    grid = np.full(
        (int(row.max()) + 1, int(column.max()) + 1),
        NODATA.encode("ascii"),
        dtype=f"S{max(heights.dtype.itemsize, len(NODATA))}",
    )
    grid[row, column] = heights
    if (grid[row, column] != heights).any():
        raise DownloadError(message("campaigns.xyz_two_heights", name=name))
    rows, columns = grid.shape
    with target.open("wb") as out:
        out.write(
            (
                f"ncols        {columns}\n"
                f"nrows        {rows}\n"
                f"xllcenter    {x.min():.2f}\n"
                f"yllcenter    {y.min():.2f}\n"
                f"cellsize     {cell:.2f}\n"
                f"nodata_value {NODATA}\n"
            ).encode("ascii")
        )
        for line in grid:
            out.write(b" ".join(line.tolist()) + b"\n")


def _member(archive: Path) -> bytes:
    """Return the content of the one file of the archive."""
    try:
        with zipfile.ZipFile(archive) as opened:
            members = [m for m in opened.infolist() if not m.is_dir()]
            if len(members) != 1:
                raise DownloadError(
                    message(
                        "campaigns.xyz_not_one_file",
                        name=archive.name,
                        count=len(members),
                    )
                )
            return opened.read(members[0])
    except (OSError, zipfile.BadZipFile, zlib.error, EOFError) as e:
        raise DownloadError(
            message("campaigns.xyz_unreadable", name=archive.name, error=reason(e))
        ) from e


def _spacing(values: NDArray[np.float64]) -> float:
    """Return the smallest distance between coordinates; ``inf`` for a single one."""
    distinct = np.unique(np.round(values, 3))
    return float(np.diff(distinct).min()) if distinct.size > 1 else float("inf")


def _cells(offsets: NDArray[np.float64], cell: float) -> NDArray[np.intp] | None:
    """Return the index of each offset on the grid, ``None`` when one lies off it."""
    if offsets.max() > _MAX_CELLS * cell:
        return None
    index = np.rint(offsets / cell)
    if (np.abs(index * cell - offsets) > _TOLERANCE_M * 1.5).any():
        return None
    return index.astype(np.intp)
