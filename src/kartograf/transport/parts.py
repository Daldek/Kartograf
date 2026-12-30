"""Finished parts of an area request that failed, kept for its next run.

A cutout of an area, or its vector features, is many requests to a slow service, one
after another. When one of them fails for good, the parts that came are moved into
``<cache_dir>/kartograf/parts`` and the next run of the same request takes them instead
of asking again. A part is known by the address of its request, so another area,
coverage, layer or grid never takes it. Parts are taken for `KEPT_FOR_S` and deleted
once the result is made of them.
"""

import hashlib
import os
import shutil
import time
from pathlib import Path
from typing import Final

from kartograf import config

KEPT_FOR_S: Final = 24 * 3600
"""How long a part is taken [s]; the service may have newer data after that."""


def parts_dir() -> Path:
    """Return the directory of the kept parts: ``<cache_dir>/kartograf/parts``."""
    return config.cache_dir() / config.TOOL / "parts"


class KeptParts:
    """The parts of one result that an earlier run left, and those this run leaves.

    Parameters
    ----------
    take : bool, optional
        Whether parts of an earlier run are taken (``False`` for ``update="force"``,
        which fetches everything again); parts are kept either way.

    Attributes
    ----------
    total : int
        The number of parts of the result, known once it is planned.
    taken, kept : int
        How many parts came from an earlier run, and how many this run left behind.
    """

    def __init__(self, *, take: bool = True) -> None:
        self.total = 0
        self.taken = 0
        self.kept = 0
        self._take = take
        self._directory = parts_dir()
        self._used: list[Path] = []
        self._drop_old()

    def _path(self, url: str) -> Path:
        return self._directory / f"{hashlib.sha256(url.encode()).hexdigest()}.part"

    def take(self, url: str, path: Path) -> bool:
        """Copy the kept part of ``url`` to ``path``; ``False`` when there is none."""
        kept = self._path(url)
        try:
            if not self._take or kept.stat().st_mtime < time.time() - KEPT_FOR_S:
                return False
            shutil.copyfile(kept, path)
        except OSError:  # none, or another run has just used it up
            path.unlink(missing_ok=True)
            return False
        self._used.append(kept)
        self.taken += 1
        return True

    def keep(self, finished: dict[str, Path]) -> None:
        """Move the finished parts of a failed run (address: file) to the cache."""
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            for url, path in finished.items():
                if self._path(url) in self._used:  # still there, and no younger
                    self.kept += 1
                    continue
                staged = self._directory / f"{path.name}.{os.getpid()}.tmp"
                shutil.move(path, staged)
                os.replace(staged, self._path(url))
                self.kept += 1
        except OSError:  # a full or read-only cache must not hide the failure
            return

    def done(self) -> None:
        """Delete the parts this run took: the result holds them now."""
        for path in self._used:
            path.unlink(missing_ok=True)

    def _drop_old(self) -> None:
        limit = time.time() - KEPT_FOR_S
        for path in self._directory.glob("*"):  # nothing when it does not exist
            try:
                if path.stat().st_mtime < limit:
                    path.unlink()
            except OSError:
                continue  # another process may be cleaning too
