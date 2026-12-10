"""Offline EMODnet for the tests of ``sea download`` (ADR-067).

``EmodnetServer`` answers the requests of a ``requests`` session from memory as EMODnet
answered them on 2026-12-10 (``tests/fixtures/sea``, its README): the recorded NetCDF of
a cutout of ERDDAP (``cutout_files``), the recorded ``HEAD`` of a published tile (its
real size) with a small ZIP of its recorded member for the ``GET`` (``tile_server``),
and the ZIP of the coastline release 2022: the recorded directory as the last bytes of
a file of the real length (``recorded_coastline``), or a small stand-in with the members
of that directory (``coastline_zip``) for which ``use_coastline`` re-pins the release.
A ``Range`` of one span is answered 206 with its ``Content-Range``; every request is
recorded and every body counts the bytes read from it.
"""

import io
import json
import re
import struct
import zipfile
import zlib
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import requests
from requests.adapters import BaseAdapter

from kartograf.core.bbox import BBox
from kartograf.download import sea as sea_download
from kartograf.sources import sea as sea_sources
from kartograf.sources.sea import COASTLINE_RELEASES, CoastlineRelease, DtmRelease
from tests.support.camels import Asked, Body, answer
from tests.support.fake_packages import zip_bytes

FIXTURES = Path(__file__).parent.parent / "fixtures" / "sea"


def recorded(name: str) -> dict[str, Any]:
    """Return the recorded answer ``<name>.headers.json`` (URL, status, headers)."""
    found: dict[str, Any] = json.loads(
        (FIXTURES / f"{name}.headers.json").read_text(encoding="utf-8")
    )
    return found


# The cutout of 4 x 3 cells off Drogden: the area asked, the cell edges it was snapped
# out to and the URL and answer of ERDDAP.
CUTOUT_BBOX = BBox(12.7001, 55.5501, 12.7039, 55.5529, "EPSG:4326")
CUTOUT_EDGES = [12.7, 55.55, 12.704166666666667, 55.553125]
CUTOUT_NAME = "12.7_55.55_12.70416667_55.553125.nc"
CUTOUT = recorded("erddap_cutout_4x3.nc")
CUTOUT_URL: str = CUTOUT["url"]
CUTOUT_NC = (FIXTURES / "erddap_cutout_4x3.nc").read_bytes()
# The tiles D5 (LAT, NetCDF) and D6 (MSL, ESRI ASCII) and their recorded members.
TILE_D5 = recorded("tile_d5_nc")
TILE_D6 = recorded("tile_d6_msl")
TILE_MEMBERS = {TILE_D5["url"]: "D5_2024.nc", TILE_D6["url"]: "D6_MSL_2024.asc"}
# The ZIP of the coastline release 2022 and its recorded tail (directory, end record).
COASTLINE = recorded("coastline_2022_tail.bin")
COASTLINE_URL: str = COASTLINE["url"]
COASTLINE_TAIL = (FIXTURES / "coastline_2022_tail.bin").read_bytes()
COASTLINE_LENGTH = int(COASTLINE["Content-Range"].rsplit("/", 1)[1])
# The members of the recorded directory in its order and with its methods (README).
COASTLINE_MEMBERS = (
    ("caribbean_2020_OSM.zip", zipfile.ZIP_STORED),
    ("Disclaimer_SD_Coastlines.pdf", zipfile.ZIP_DEFLATED),
    ("Europe_2022_satellite_coastline_HAT.zip", zipfile.ZIP_STORED),
    ("Europe_2022_satellite_coastline_LAT.zip", zipfile.ZIP_STORED),
    ("Europe_2022_satellite_coastline_MSL.zip", zipfile.ZIP_STORED),
    ("Europe_coastline_2020_OSM.zip", zipfile.ZIP_STORED),
)
MSL_MEMBER = "Europe_2022_satellite_coastline_MSL.zip"
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")
_CENTRAL = struct.Struct("<4s6H3I5H2I")


class EmodnetServer(BaseAdapter):
    """Answer the requests of a session from memory and record them.

    ``files``: URL -> (body, headers) of a ``GET``; a ``Range`` of one span is answered
    206 with its ``Content-Range``, or ignored (200 and the whole body) without
    ``ranges``. ``lengths``: URL -> the length of a file whose ``files`` body is its
    last bytes only, the bytes before them zeros (read by ranges only). ``heads``:
    URL -> the headers of the answer to a ``HEAD``. Any other request answers 404.
    ``asked``: every request in order; ``bodies``: the body of every answer, counting
    the bytes read from it.
    """

    def __init__(
        self,
        files: Mapping[str, tuple[bytes, Mapping[str, str]]] | None = None,
        *,
        heads: Mapping[str, Mapping[str, str]] | None = None,
        lengths: Mapping[str, int] | None = None,
        ranges: bool = True,
    ) -> None:
        super().__init__()
        self.files = dict(files or {})
        self.heads = dict(heads or {})
        self.lengths = dict(lengths or {})
        self.ranges = ranges
        self.asked: list[Asked] = []
        self.bodies: list[Body] = []

    def send(
        self,
        request: requests.PreparedRequest,
        stream: bool = False,
        timeout: Any = None,
        verify: Any = True,
        cert: Any = None,
        proxies: Any = None,
    ) -> requests.Response:
        """Return the answer to ``request`` and record both."""
        url, method = request.url or "", request.method or ""
        span = request.headers.get("Range")
        asked = span if isinstance(span, str) else None
        self.asked.append(Asked(method, url, asked))
        status, headers, body = self._answer(method, url, asked)
        response = answer(request, status, headers, b"")
        response.raw = Body(body if method == "GET" else b"")
        self.bodies.append(response.raw)
        return response

    def _answer(
        self, method: str, url: str, span: str | None
    ) -> tuple[int, dict[str, str], bytes]:
        if method == "HEAD" and url in self.heads:
            return 200, dict(self.heads[url]), b""
        if url not in self.files:
            return 404, {}, b""
        tail, headers = self.files[url]
        length = self.lengths.get(url, len(tail))
        if not self.ranges or span is None:
            assert length == len(tail), f"{url}: only its last bytes, read by ranges"
            return 200, {**headers, "Content-Length": str(length)}, tail
        found = _RANGE.fullmatch(span)
        assert found is not None and (found[1] or found[2]), span
        if found[1]:
            first = int(found[1])
            last = min(int(found[2]), length - 1) if found[2] else length - 1
        else:
            first, last = max(length - int(found[2]), 0), length - 1
        start = length - len(tail)  # the first byte of the file that is known
        body = bytes(max(0, min(last + 1, start) - first)) + (
            tail[max(first - start, 0) : last + 1 - start] if last >= start else b""
        )
        return (
            206,
            {
                **headers,
                "Content-Range": f"bytes {first}-{last}/{length}",
                "Content-Length": str(len(body)),
            },
            body,
        )

    def session(self) -> requests.Session:
        """Return a new session that only this server answers."""
        session = requests.Session()
        session.mount("https://", self)
        session.mount("http://", self)
        return session

    def close(self) -> None:
        """Release nothing: the files are in memory."""


def serve(monkeypatch: pytest.MonkeyPatch, server: EmodnetServer) -> EmodnetServer:
    """Make ``server`` answer every request of ``sea download`` for one test."""
    session = server.session()
    monkeypatch.setattr(sea_download, "_session", lambda: session)
    return server


def cutout_files(
    body: bytes = CUTOUT_NC, content_type: str = CUTOUT["Content-Type"]
) -> dict[str, tuple[bytes, Mapping[str, str]]]:
    """Return the answer of ERDDAP to the recorded cutout (decoded: no coding)."""
    return {CUTOUT_URL: (body, {"Content-Type": content_type})}


def tile_server(*, members: Mapping[str, bytes] | None = None) -> EmodnetServer:
    """Return the recorded ``HEAD`` of the tiles D5 and D6 and a ZIP for their ``GET``.

    The ZIP of a tile holds its recorded member; ``members`` replaces the body of the
    ``GET`` of a URL.
    """
    bodies = {url: zip_bytes([name]) for url, name in TILE_MEMBERS.items()}
    bodies.update(members or {})
    heads = {
        tile["url"]: {
            name: value
            for name, value in tile.items()
            if name not in ("url", "method", "status")
        }
        for tile in (TILE_D5, TILE_D6)
    }
    return EmodnetServer(
        {
            url: (body, {"Content-Type": "application/zip"})
            for url, body in bodies.items()
        },
        heads=heads,
    )


def recorded_coastline(tail: bytes = COASTLINE_TAIL) -> EmodnetServer:
    """Return the ZIP of the coastline 2022 of the recorded length with ``tail`` at
    its end (the recorded directory and end record unless edited)."""
    return EmodnetServer(
        {COASTLINE_URL: (tail, {"Content-Type": COASTLINE["Content-Type"]})},
        lengths={COASTLINE_URL: COASTLINE_LENGTH},
    )


def with_crc(tail: bytes, member: str, crc32: int) -> bytes:
    """Return the recorded tail with the CRC of ``member`` in its directory edited."""
    name = member.encode("utf-8")
    header = tail.index(name) - _CENTRAL.size
    assert tail[header : header + 4] == b"PK\x01\x02", member
    return tail[: header + 16] + struct.pack("<I", crc32) + tail[header + 20 :]


def level_archive(member: str) -> bytes:
    """Return the stand-in of an archive of the coastline: a ZIP of a shapefile."""
    stem = member.removesuffix(".zip")
    return zip_bytes([f"{stem}.shp", f"{stem}.shx", f"{stem}.dbf", f"{stem}.prj"])


def coastline_zip(
    bodies: Mapping[str, bytes] | None = None,
    *,
    methods: Mapping[str, int] | None = None,
    names: Mapping[str, str] | None = None,
    extra: tuple[str, bytes] | None = None,
) -> bytes:
    """Return a small ZIP with the members of the recorded directory, in its order.

    Each member a small body (``level_archive`` of an archive), with the method of the
    recorded directory; ``bodies``, ``methods`` and ``names`` replace those of a member
    by its recorded name, ``extra`` adds a stored member at the end.
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, method in COASTLINE_MEMBERS:
            body = (bodies or {}).get(name)
            if body is None:
                body = level_archive(name) if name.endswith(".zip") else b"%PDF-1.4"
            info = zipfile.ZipInfo(
                (names or {}).get(name, name), (2023, 2, 28, 18, 52, 54)
            )
            info.compress_type = (methods or {}).get(name, method)
            archive.writestr(info, body)
        if extra is not None:
            info = zipfile.ZipInfo(extra[0], (2023, 2, 28, 18, 52, 54))
            archive.writestr(info, extra[1])
    return buffer.getvalue()


def coastline_server(served: bytes, *, ranges: bool = True) -> EmodnetServer:
    """Return the ZIP of the coastline 2022 as ``served`` (a stand-in)."""
    return EmodnetServer(
        {COASTLINE_URL: (served, {"Content-Type": COASTLINE["Content-Type"]})},
        ranges=ranges,
    )


def pinned_to(served: bytes, *, size: int | None = None) -> CoastlineRelease:
    """Return the release 2022 re-pinned to the stand-in ``served``.

    The length of the ZIP (``size`` instead of it) and the size and CRC of each level
    as ``served`` holds it; everything else as registered.
    """
    archive = zipfile.ZipFile(io.BytesIO(served))
    release = COASTLINE_RELEASES[0]
    members = tuple(
        replace(
            member,
            size=archive.getinfo(member.path).file_size,
            crc32=f"{archive.getinfo(member.path).CRC:08x}",
        )
        for member in release.members
    )
    return replace(release, size=len(served) if size is None else size, members=members)


def use_releases(
    monkeypatch: pytest.MonkeyPatch,
    *,
    dtm: tuple[DtmRelease, ...] | None = None,
    coastline: tuple[CoastlineRelease, ...] | None = None,
) -> None:
    """Put the release tables ``dtm`` and ``coastline`` in place for one test."""
    for module in (sea_download, sea_sources):
        if dtm is not None:
            monkeypatch.setattr(module, "DTM_RELEASES", dtm)
        if coastline is not None:
            monkeypatch.setattr(module, "COASTLINE_RELEASES", coastline)


def use_coastline(monkeypatch: pytest.MonkeyPatch, release: CoastlineRelease) -> None:
    """Put ``release`` in place of the coastline 2022 for one test (2024 kept)."""
    use_releases(monkeypatch, coastline=(release, *COASTLINE_RELEASES[1:]))


def crc_of(body: bytes) -> str:
    """Return the CRC-32 of ``body`` as the registry writes it."""
    return f"{zlib.crc32(body):08x}"
