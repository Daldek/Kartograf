"""
Tests for the MetadataCache module and its provider integrations.

Tests cover:
- MetadataCache record caching (set, get, TTL expiry, overwrite, key parts)
- MetadataCache TERYT caching (set, get, TTL expiry)
- MetadataCache management (clear, stats, vacuum, close)
- Lazy opening (no database file until the first write; CLI cache commands)
- Migration of a legacy database (url_cache table dropped)
- GugikProvider cache integration (hit, no-coverage hit, miss, K3-safe failure;
  key = (variant source, resolution label, vertical CRS, sheet))
- GugikNmptProvider cache integration (its own variant key "pl.gugik.nmpt")
- Bdot10kProvider TERYT cache integration (cache passed to PRG discovery, hit)
- SoilGridsProvider cache parameter acceptance
- CLI cache commands (stats, clear, path)
- Index area cache of the availability report (key -> JSON payload, TTL,
  refresh, management)
"""

import logging
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from kartograf.cache.defaults import default_cache_path
from kartograf.cache.metadata import MetadataCache
from kartograf.cli.commands import create_parser, main
from kartograf.core.bbox import BBox
from kartograf.exceptions import DownloadError, NoCoverageError
from kartograf.providers.pl.bdot10k import Bdot10kProvider
from kartograf.providers.pl.gugik import GugikProvider
from kartograf.providers.pl.gugik_nmpt import GugikNmptProvider
from kartograf.providers.soilgrids import SoilGridsProvider
from tests.conftest import (
    render_wfs_body,
    wfs_endpoint,
    wfs_record,
    wfs_requests,
    wfs_response,
    wfs_types,
)
from tests.support.errors import without_error_document

SHEET = "N-34-130-D-d-2-4"

# Record cache keys of the variants (variant source, label, vertical CRS, sheet)
NMT_1M = ("pl.gugik.nmt_1m", "1m", "EVRF2007", SHEET)
NMT_5M = ("pl.gugik.nmt_5m", "5m", "EVRF2007", SHEET)
NMPT_1M = ("pl.gugik.nmpt", "1m", "EVRF2007", SHEET)
NMT_EVRF2007 = wfs_endpoint("nmt_evrf2007")

# A `source` payload with the SkorowidzRecord.to_source keys (cache contract).
SOURCE = {
    "url": (
        f"https://opendata.geoportal.gov.pl/NumDaneWys/NMT/78955/78955_1_{SHEET}.asc"
    ),
    "index_url": NMT_EVRF2007,
    "layer": "SkorowidzNMT2024",
    "sheet": SHEET,
    "acquisition_date": "2024-09-03",
    "acquisition_year": "2024",
    "pzgik_date": "2024-09-03",
    "resolution_m": 1.0,
    "declared_crs": "PL-1992",
    "full_sheet": True,
    "survey_work_id": None,
    "data_source": None,
    "height_rmse_m": None,
    "position_rmse_m": None,
    "archive_module": None,
    "declared_vertical_crs": None,
}


def _wfs_session(records: list[dict], endpoint: str = NMT_EVRF2007) -> Mock:
    """Session answering ``records`` from ``endpoint``, an empty collection
    from every other index service (the P10 query of the other height system)."""
    session = Mock(spec=requests.Session)

    def get(url, *args, **kwargs):
        if url.startswith(f"{endpoint}?"):
            return wfs_response(render_wfs_body(records))
        return wfs_response(render_wfs_body([]))

    session.get.side_effect = get
    return session


# =========================================================================
# Fixtures
# =========================================================================


@pytest.fixture
def cache_path(tmp_path):
    """Return a temporary cache database path."""
    return tmp_path / "test_cache.db"


@pytest.fixture
def cache(cache_path):
    """Create and return a MetadataCache instance with a temp db."""
    c = MetadataCache(db_path=cache_path)
    yield c
    c.close()


@pytest.fixture
def short_ttl_cache(cache_path):
    """Create a MetadataCache with very short TTL (1 second)."""
    c = MetadataCache(db_path=cache_path, ttl_seconds=1)
    yield c
    c.close()


# =========================================================================
# TestMetadataCacheRecord
# =========================================================================


class TestMetadataCacheRecord:
    """The record_cache table: a JSON payload under (product, res, vcrs, sheet)."""

    def test_set_and_get_round_trip(self, cache):
        """A nested payload comes back 1:1 (JSON round-trip, also None/float)."""
        cache.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
        assert cache.get_record("nmt", "1m", "EVRF2007", SHEET) == {"source": SOURCE}

    def test_no_coverage_payload_round_trip(self, cache):
        cache.set_record("nmt", "1m", "EVRF2007", SHEET, {"no_coverage": True})
        assert cache.get_record("nmt", "1m", "EVRF2007", SHEET) == {"no_coverage": True}

    def test_get_returns_none_when_missing(self, cache):
        assert cache.get_record("nmt", "1m", "EVRF2007", SHEET) is None

    def test_ttl_expiry(self, short_ttl_cache):
        """An entry expires after ttl_seconds and is removed opportunistically."""
        short_ttl_cache.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
        assert short_ttl_cache.get_record("nmt", "1m", "EVRF2007", SHEET) is not None

        time.sleep(1.1)

        assert short_ttl_cache.get_record("nmt", "1m", "EVRF2007", SHEET) is None
        count = short_ttl_cache._conn.execute(
            "SELECT COUNT(*) FROM record_cache"
        ).fetchone()[0]
        assert count == 0

    def test_overwrite_same_key(self, cache):
        """Same key: the new payload replaces the old (e.g. no_coverage -> source)."""
        cache.set_record("nmt", "1m", "EVRF2007", SHEET, {"no_coverage": True})
        cache.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
        assert cache.get_record("nmt", "1m", "EVRF2007", SHEET) == {"source": SOURCE}
        assert cache.stats()["record_count"] == 1

    @pytest.mark.parametrize(
        "other_key",
        [
            ("nmpt", "1m", "EVRF2007", SHEET),
            ("nmt", "5m", "EVRF2007", SHEET),
            ("nmt", "1m", "KRON86", SHEET),
            ("nmt", "1m", "EVRF2007", "N-34-130-D-d-2-3"),
        ],
        ids=["product", "resolution", "vertical_crs", "godlo"],
    )
    def test_each_key_part_separates_entries(self, cache, other_key):
        """Each of the 4 key fields separates entries — no leaks between them."""
        other_payload = {"source": {**SOURCE, "url": "https://other/file.asc"}}
        cache.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
        assert cache.get_record(*other_key) is None
        cache.set_record(*other_key, other_payload)
        assert cache.get_record("nmt", "1m", "EVRF2007", SHEET) == {"source": SOURCE}
        assert cache.get_record(*other_key) == other_payload


# =========================================================================
# TestMetadataCacheTERYT
# =========================================================================


class TestMetadataCacheTERYT:
    """Tests for TERYT caching operations."""

    def test_set_and_get(self, cache):
        """Test that set_teryt followed by get_teryt returns the code."""
        cache.set_teryt(500000.0, 400000.0, "1465")
        result = cache.get_teryt(500000.0, 400000.0)
        assert result == "1465"

    def test_get_returns_none_when_missing(self, cache):
        """Test that get_teryt returns None for uncached entries."""
        result = cache.get_teryt(500000.0, 400000.0)
        assert result is None

    def test_ttl_expiry(self, short_ttl_cache):
        """Test that Wpisy TERYT expire after TTL."""
        short_ttl_cache.set_teryt(500000.0, 400000.0, "1465")
        assert short_ttl_cache.get_teryt(500000.0, 400000.0) is not None

        time.sleep(1.1)

        assert short_ttl_cache.get_teryt(500000.0, 400000.0) is None

    def test_different_points_are_separate(self, cache):
        """Test that different coordinates have separate entries."""
        cache.set_teryt(500000.0, 400000.0, "1465")
        cache.set_teryt(600000.0, 500000.0, "2465")
        assert cache.get_teryt(500000.0, 400000.0) == "1465"
        assert cache.get_teryt(600000.0, 500000.0) == "2465"

    def test_overwrite(self, cache):
        """Test that setting the same point overwrites the TERYT."""
        cache.set_teryt(500000.0, 400000.0, "1465")
        cache.set_teryt(500000.0, 400000.0, "1466")
        assert cache.get_teryt(500000.0, 400000.0) == "1466"


class TestTerytBboxCache:
    """The teryt_bbox_cache table (A1/U5): powiat TERYT codes per area."""

    B = BBox(1.0, 2.0, 3.0, 4.0, "EPSG:2180")

    def test_round_trip(self, tmp_path):
        cache = MetadataCache(db_path=tmp_path / "c.db")
        assert cache.get_teryts_for_bbox(self.B) is None
        cache.set_teryts_for_bbox(self.B, ["0208", "0224"])
        assert cache.get_teryts_for_bbox(self.B) == ["0208", "0224"]

    def test_empty_list_is_cached(self, tmp_path):
        cache = MetadataCache(db_path=tmp_path / "c.db")
        cache.set_teryts_for_bbox(self.B, [])
        assert cache.get_teryts_for_bbox(self.B) == []

    def test_refresh_mode_misses(self, tmp_path):
        MetadataCache(db_path=tmp_path / "c.db").set_teryts_for_bbox(self.B, ["0208"])
        fresh = MetadataCache(db_path=tmp_path / "c.db", refresh=True)
        assert fresh.get_teryts_for_bbox(self.B) is None

    def test_counted_cleared_and_pruned(self, tmp_path):
        cache = MetadataCache(db_path=tmp_path / "c.db", ttl_seconds=0)
        cache.set_teryts_for_bbox(self.B, ["0208"])
        assert cache.stats()["teryt_count"] == 1
        assert cache.prune_expired() == 1
        cache.set_teryts_for_bbox(self.B, ["0208"])
        cache.clear()
        assert cache.stats()["teryt_count"] == 0


# =========================================================================
# TestMetadataCacheSheet
# =========================================================================


class TestMetadataCacheSheet:
    """The sheet_cache table (CZ sheet index) - TTL per SHEET_TTL_SECONDS."""

    _PAYLOAD = {
        "godlo": "CTES96",
        "name": "Cesky Tesin 8-6",
        "bbox": [-450000.0, -1105000.0, -447500.0, -1103000.0],
        "bbox_crs": "EPSG:5514",
        "podil": 0.507,
        "in_cz": None,
    }

    def test_set_and_get(self, cache):
        cache.set_sheet("cz_sm5", "CTES96", self._PAYLOAD)
        assert cache.get_sheet("cz_sm5", "CTES96") == self._PAYLOAD

    def test_get_returns_none_when_missing(self, cache):
        assert cache.get_sheet("cz_sm5", "XXXX99") is None

    def test_systems_are_separate(self, cache):
        cache.set_sheet("cz_sm5", "CTES96", self._PAYLOAD)
        assert cache.get_sheet("cz_tm33", "CTES96") is None

    def test_sheet_ttl_expiry(self, cache, monkeypatch):
        cache.set_sheet("cz_sm5", "CTES96", self._PAYLOAD)
        monkeypatch.setattr("kartograf.cache.metadata.SHEET_TTL_SECONDS", 0)
        assert cache.get_sheet("cz_sm5", "CTES96") is None
        # entry removed opportunistically
        row = cache._conn.execute("SELECT COUNT(*) FROM sheet_cache").fetchone()
        assert row[0] == 0

    def test_sheet_ttl_independent_from_record_ttl(self, cache_path):
        """ttl_seconds=1 (record/teryt) does not apply to sheet_cache (TTL 30 days)."""
        c = MetadataCache(db_path=cache_path, ttl_seconds=1)
        c.set_sheet("cz_sm5", "CTES96", self._PAYLOAD)
        time.sleep(1.1)
        assert c.get_sheet("cz_sm5", "CTES96") == self._PAYLOAD
        c.close()

    def test_prune_expired_covers_sheet_cache(self, cache, monkeypatch):
        cache.set_sheet("cz_sm5", "CTES96", self._PAYLOAD)
        monkeypatch.setattr("kartograf.cache.metadata.SHEET_TTL_SECONDS", 0)
        assert cache.prune_expired() == 1

    def test_old_database_gains_sheet_table(self, cache_path):
        """An old database (without sheet_cache) is upgraded on open."""
        c = MetadataCache(db_path=cache_path)
        c.set_teryt(1.0, 2.0, "1465")  # first write creates the database
        c._conn.execute("DROP TABLE sheet_cache")
        c._conn.commit()
        c._conn.close()
        c._conn = None
        c2 = MetadataCache(db_path=cache_path)
        assert c2.stats()["sheet_count"] == 0
        c2.close()


# =========================================================================
# TestMetadataCacheMigration
# =========================================================================


class TestMetadataCacheMigration:
    """An old cache file (0.6.x, url_cache table) migrates on open."""

    def test_legacy_url_cache_table_is_dropped(self, cache_path):
        conn = sqlite3.connect(str(cache_path))
        conn.execute(
            """
            CREATE TABLE url_cache (
                godlo TEXT NOT NULL,
                resolution TEXT NOT NULL,
                vertical_crs TEXT NOT NULL,
                product TEXT NOT NULL,
                url TEXT NOT NULL,
                cached_at REAL NOT NULL,
                PRIMARY KEY (godlo, resolution, vertical_crs, product)
            )
            """
        )
        conn.execute(
            "INSERT INTO url_cache VALUES (?, ?, ?, ?, ?, ?)",
            (SHEET, "1m", "EVRF2007", "nmt", "https://old/file.asc", time.time()),
        )
        conn.commit()
        conn.close()

        c = MetadataCache(db_path=cache_path)
        try:
            # the existing file is opened (and migrated) by the first read
            assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
            tables = {
                row[0]
                for row in c._conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            assert "url_cache" not in tables
            assert "record_cache" in tables
            assert c.stats()["record_count"] == 0
        finally:
            c.close()


class TestStrictMode:
    """A9: strict=True turns the disabled-cache state into CacheError."""

    def _broken(self, tmp_path, **kw):
        db = tmp_path / "cache.db"
        db.write_bytes(b"not a sqlite database at all" * 10)
        return MetadataCache(db_path=db, **kw)

    def test_default_disables_silently(self, tmp_path):
        messages = []
        cache = self._broken(tmp_path, on_disabled=messages.append)
        assert cache.get_teryt(1.0, 2.0) is None
        assert cache.error is not None
        assert len(messages) == 1

    def test_strict_raises_cache_error(self, tmp_path):
        from kartograf.exceptions import CacheError

        cache = self._broken(tmp_path, strict=True)
        with pytest.raises(CacheError, match="metadata cache unreadable"):
            cache.get_teryt(1.0, 2.0)

    def test_strict_raises_on_every_later_call(self, tmp_path):
        from kartograf.exceptions import CacheError

        cache = self._broken(tmp_path, strict=True)
        with pytest.raises(CacheError):
            cache.get_teryt(1.0, 2.0)
        with pytest.raises(CacheError):
            cache.set_teryt(1.0, 2.0, "1465")

    def test_strict_still_reports_on_disabled_once(self, tmp_path):
        from kartograf.exceptions import CacheError

        messages = []
        cache = self._broken(tmp_path, strict=True, on_disabled=messages.append)
        for _ in range(2):
            with pytest.raises(CacheError):
                cache.get_teryt(1.0, 2.0)
        assert len(messages) == 1

    def test_strict_healthy_cache_works(self, tmp_path):
        cache = MetadataCache(db_path=tmp_path / "ok.db", strict=True)
        cache.set_teryt(1.0, 2.0, "1465")
        assert cache.get_teryt(1.0, 2.0) == "1465"
        cache.close()


# =========================================================================
# TestMetadataCacheManagement
# =========================================================================


class TestMetadataCacheManagement:
    """Tests for cache management operations."""

    def test_clear(self, cache):
        """Test that clear removes all entries."""
        cache.set_record("nmt", "1m", "EVRF2007", "A", {"no_coverage": True})
        cache.set_teryt(1.0, 2.0, "1234")
        cache.set_sheet("cz_sm5", "CTES96", {"podil": 0.5})
        cache.set_atom_entries("feed|pattern", '"e1"', {"CTES96": {}})
        cache.clear()
        assert cache.get_record("nmt", "1m", "EVRF2007", "A") is None
        assert cache.get_teryt(1.0, 2.0) is None
        assert cache.get_sheet("cz_sm5", "CTES96") is None
        assert cache.get_atom_entries("feed|pattern") is None

    def test_stats(self, cache):
        """Test that stats returns correct counts."""
        st = cache.stats()
        assert st["record_count"] == 0
        assert st["teryt_count"] == 0
        assert st["sheet_count"] == 0

        cache.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})
        cache.set_record("nmt", "1m", "EVRF2007", "B", {"no_coverage": True})
        cache.set_teryt(1.0, 2.0, "1234")
        cache.set_sheet("cz_sm5", "CTES96", {"podil": 0.5})

        st = cache.stats()
        assert st["record_count"] == 2
        assert st["teryt_count"] == 1
        assert st["sheet_count"] == 1
        assert st["db_size_bytes"] > 0
        assert "db_path" in st

    def test_vacuum(self, cache):
        """Test that vacuum runs without error."""
        cache.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})
        cache.clear()
        cache.vacuum()  # Should not raise

    def test_close(self, cache_path):
        """Test that close properly closes the connection."""
        c = MetadataCache(db_path=cache_path)
        c.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})
        c.close()
        # After close, the internal conn should be None
        assert c._conn is None

    def test_repr(self, cache):
        """Test repr output."""
        r = repr(cache)
        assert "MetadataCache" in r
        assert "ttl_seconds" in r


# =========================================================================
# TestGugikProviderCacheIntegration
# =========================================================================


class TestGugikProviderCacheIntegration:
    """GugikProvider._resolve_sheet: cache -> WFS index -> cache."""

    def test_cache_hit_source_skips_network(self, cache):
        """A `source` hit = no network; URL and source_info from the payload."""
        cache.set_record(*NMT_1M, {"source": SOURCE})

        mock_session = Mock(spec=requests.Session)
        provider = GugikProvider(
            session=mock_session, cache=cache, vertical_crs="EVRF2007", resolution="1m"
        )

        assert provider._resolve_sheet(SHEET).url == SOURCE["url"]
        mock_session.get.assert_not_called()
        assert provider.source_info(SHEET) == SOURCE

    def test_cache_hit_no_coverage_raises_without_network(self, cache):
        cache.set_record(*NMT_1M, {"no_coverage": True})

        mock_session = Mock(spec=requests.Session)
        provider = GugikProvider(
            session=mock_session, cache=cache, vertical_crs="EVRF2007", resolution="1m"
        )

        with pytest.raises(NoCoverageError, match=SHEET):
            provider._resolve_sheet(SHEET)
        mock_session.get.assert_not_called()

    def test_cache_miss_queries_wfs_and_stores_source(self, cache):
        """Miss: one GetFeature of the variant's service; cache gets `source`."""
        record = wfs_record(SHEET, akt_data="2025-05-01")
        mock_session = _wfs_session([record])

        provider = GugikProvider(
            session=mock_session, cache=cache, vertical_crs="EVRF2007", resolution="1m"
        )
        result = provider._resolve_sheet(SHEET).url

        assert result == record["url_do_pobrania"]
        assert mock_session.get.call_count == 1
        cached = cache.get_record(*NMT_1M)
        assert cached["source"]["url"] == record["url_do_pobrania"]
        assert cached["source"]["index_url"] == NMT_EVRF2007
        assert cached["source"]["layer"] == "SkorowidzNMT2025"
        assert provider.source_info(SHEET) == cached["source"]

    def test_no_coverage_hints_survive_cache(self, cache):
        """NoCoverageError hints: stored in the cache and restored from a hit."""
        sheet = "N-33-90-C-c-2-4"
        mock_session = _wfs_session([wfs_record(sheet, resolution="5.00 m")])
        provider = GugikProvider(
            session=mock_session, cache=cache, vertical_crs="EVRF2007", resolution="1m"
        )
        with pytest.raises(NoCoverageError) as first:
            provider._resolve_sheet(sheet)
        assert first.value.hints == (
            (
                "The GUGiK sheet index has this sheet in NMT 5m EVRF2007 - use "
                "--resolution 5m"
            ),
        )
        key = ("pl.gugik.nmt_1m", "1m", "EVRF2007", sheet)
        assert cache.get_record(*key)["hints"] == list(first.value.hints)

        offline = Mock(spec=requests.Session)
        with pytest.raises(NoCoverageError) as hit:
            GugikProvider(
                session=offline, cache=cache, vertical_crs="EVRF2007", resolution="1m"
            )._resolve_sheet(sheet)
        offline.get.assert_not_called()
        assert hit.value.hints == first.value.hints

    def test_old_cache_entry_without_hints_gives_no_hints(self, cache):
        cache.set_record(*NMT_1M, {"no_coverage": True, "message": "Brak. X"})
        with pytest.raises(NoCoverageError) as hit:
            GugikProvider(
                session=Mock(spec=requests.Session),
                cache=cache,
                vertical_crs="EVRF2007",
                resolution="1m",
            )._resolve_sheet(SHEET)
        assert hit.value.hints == ()

    def test_cache_miss_empty_index_stores_no_coverage(self, cache):
        """A valid empty answer of every yearly type = confirmed no coverage."""
        mock_session = _wfs_session([])

        provider = GugikProvider(
            session=mock_session, cache=cache, vertical_crs="EVRF2007", resolution="1m"
        )
        with pytest.raises(NoCoverageError, match=SHEET):
            provider._resolve_sheet(SHEET)

        own = wfs_requests(mock_session, NMT_EVRF2007)
        assert len(own) == 1  # one GetFeature with every yearly type
        assert own[0]["TYPENAMES"] == ",".join(wfs_types("nmt_evrf2007"))
        cached = cache.get_record(*NMT_1M)
        assert cached is not None and cached["no_coverage"] is True
        assert "No NMT 1m data for" in cached["message"]

    def test_query_failure_is_not_cached_as_no_coverage(self, cache):
        """K3-safe: network failure = DownloadError, the cache stays empty."""
        mock_session = Mock(spec=requests.Session)
        mock_session.get.side_effect = [requests.ConnectionError("boom")] * 3

        provider = GugikProvider(
            session=mock_session, cache=cache, vertical_crs="EVRF2007", resolution="1m"
        )
        with patch("time.sleep") as sleep, pytest.raises(DownloadError) as excinfo:
            provider._resolve_sheet(SHEET)

        assert not isinstance(excinfo.value, NoCoverageError)
        assert "SkorowidzNMT" in str(excinfo.value)
        assert "the result would be incomplete" in str(excinfo.value)
        assert mock_session.get.call_count == 3
        assert sleep.call_count == 2
        assert cache.get_record(*NMT_1M) is None

    def test_no_cache_backward_compat(self):
        """cache=None: the same resolution, without writing."""
        record = wfs_record(SHEET)
        provider = GugikProvider(
            session=_wfs_session([record]), vertical_crs="EVRF2007", resolution="1m"
        )
        assert provider._resolve_sheet(SHEET).url == record["url_do_pobrania"]

    def test_5m_resolution_with_cache(self, cache):
        """5m key: a hit without network, a miss writes under the 5m variant."""
        cache.set_record(*NMT_5M, {"source": {**SOURCE, "resolution_m": 5.0}})
        mock_session = Mock(spec=requests.Session)
        provider = GugikProvider(
            session=mock_session, resolution="5m", cache=cache, vertical_crs="EVRF2007"
        )
        assert provider._resolve_sheet(SHEET).url == SOURCE["url"]
        mock_session.get.assert_not_called()

        cache.clear()
        url_5m = "https://opendata.geoportal.gov.pl/NumDaneWys/NMT/5m/x.asc"
        mock_session.get.side_effect = _wfs_session(
            [wfs_record(SHEET), wfs_record(SHEET, resolution="5.00 m", url=url_5m)]
        ).get.side_effect
        assert provider._resolve_sheet(SHEET).url == url_5m
        cached = cache.get_record(*NMT_5M)
        assert cached["source"]["url"] == url_5m
        assert cached["source"]["resolution_m"] == 5.0
        assert cache.get_record(*NMT_1M) is None


# =========================================================================
# TestGugikNmptProviderCacheIntegration
# =========================================================================


class TestGugikNmptProviderCacheIntegration:
    """GugikNmptProvider uses its own variant key (not the NMT one)."""

    def test_cache_hit_source_skips_network(self, cache):
        nmpt_source = {**SOURCE, "url": "https://opendata.cached.com/nmpt.asc"}
        cache.set_record(*NMPT_1M, {"source": nmpt_source})

        mock_session = Mock(spec=requests.Session)
        provider = GugikNmptProvider(
            session=mock_session, cache=cache, vertical_crs="EVRF2007", resolution="1m"
        )

        assert provider._resolve_sheet(SHEET).url == nmpt_source["url"]
        mock_session.get.assert_not_called()

    def test_nmt_entry_does_not_serve_nmpt(self, cache):
        """An NMT entry is no NMPT hit - the miss goes to the NMPT index."""
        cache.set_record(*NMT_1M, {"source": SOURCE})
        nmpt_url = "https://opendata.geoportal.gov.pl/NumDaneWys/NMPT/1/x.asc"
        nmpt_index = wfs_endpoint("nmpt_evrf2007")
        mock_session = _wfs_session(
            [wfs_record(SHEET, product="NMPT", akt_data="2025-05-01", url=nmpt_url)],
            endpoint=nmpt_index,
        )

        provider = GugikNmptProvider(
            session=mock_session, cache=cache, vertical_crs="EVRF2007", resolution="1m"
        )
        assert provider._resolve_sheet(SHEET).url == nmpt_url

        assert len(wfs_requests(mock_session, nmpt_index)) == 1
        assert mock_session.get.call_count == 1
        cached = cache.get_record(*NMPT_1M)
        assert cached["source"]["url"] == nmpt_url
        assert cached["source"]["layer"] == "SkorowidzNMPT2025"
        assert cache.get_record(*NMT_1M) == {"source": SOURCE}


# =========================================================================
# TestBdot10kCacheIntegration
# =========================================================================


class TestBdot10kCacheIntegration:
    """A13/U5: Bdot10kProvider passes its cache to the PRG TERYT discovery."""

    AREA = BBox(340000, 290000, 350000, 300000, "EPSG:2180")

    def test_teryts_for_area_passes_cache(self, cache):
        provider = Bdot10kProvider(session=Mock(spec=requests.Session), cache=cache)
        with patch(
            "kartograf.providers.pl.bdot10k.discover_teryts_for_bbox",
            return_value=["0208"],
        ) as discover:
            assert provider.teryts_for_area(self.AREA) == ["0208"]
        assert discover.call_args.kwargs["cache"] is cache

    def test_second_call_is_cache_hit(self, cache):
        body = (
            Path(__file__).parent.parent
            / "fixtures"
            / "gugik_prg"
            / "real_2026_10_08"
            / "two_counties.xml"
        ).read_bytes()
        response = Mock(status_code=200, content=body, text=body.decode())
        response.raise_for_status = Mock()
        session = Mock(spec=requests.Session)
        session.get.return_value = response
        provider = Bdot10kProvider(session=session, cache=cache)
        assert provider.teryts_for_area(self.AREA) == ["0208", "0224"]
        assert provider.teryts_for_area(self.AREA) == ["0208", "0224"]
        assert session.get.call_count == 1


# =========================================================================
# TestSoilGridsCacheIntegration
# =========================================================================


class TestSoilGridsCacheIntegration:
    """Tests for SoilGridsProvider cache parameter."""

    def test_accepts_cache_parameter(self, cache):
        """Test that SoilGridsProvider accepts cache parameter."""
        provider = SoilGridsProvider(cache=cache)
        assert provider._cache is cache

    def test_no_cache_backward_compat(self):
        """Test SoilGridsProvider works without cache."""
        provider = SoilGridsProvider()
        assert provider._cache is None


# =========================================================================
# TestCLICacheCommands
# =========================================================================


class TestCLICacheCommands:
    """Tests for CLI cache subcommands."""

    def test_parser_accepts_cache_stats(self):
        """Test that parser accepts 'cache stats'."""
        parser = create_parser()
        args = parser.parse_args(["cache", "stats"])
        assert args.command == "cache"
        assert args.cache_command == "stats"

    def test_parser_accepts_cache_clear(self):
        """Test that parser accepts 'cache clear'."""
        parser = create_parser()
        args = parser.parse_args(["cache", "clear"])
        assert args.command == "cache"
        assert args.cache_command == "clear"

    def test_parser_accepts_cache_path(self):
        """Test that parser accepts 'cache path'."""
        parser = create_parser()
        args = parser.parse_args(["cache", "path"])
        assert args.command == "cache"
        assert args.cache_command == "path"

    def test_cmd_cache_stats(self, tmp_path, monkeypatch, capsys):
        """Test that 'cache stats' prints statistics."""
        monkeypatch.chdir(tmp_path)
        c = MetadataCache(db_path=default_cache_path())
        c.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})
        c.close()

        result = main(["cache", "stats"])
        assert result == 0
        captured = capsys.readouterr()
        assert "Wpisy rekordów: 1" in captured.out
        assert "Wpisy TERYT" in captured.out
        assert "Wpisy arkuszy:" in captured.out

    def test_cmd_cache_clear(self, tmp_path, monkeypatch, capsys):
        """Test that 'cache clear' clears and vacuums."""
        monkeypatch.chdir(tmp_path)
        # First populate some data
        c = MetadataCache(db_path=default_cache_path())
        c.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})
        c.close()

        result = main(["cache", "clear", "--yes"])
        assert result == 0
        captured = capsys.readouterr()
        assert "wyczyszczony" in captured.out.lower()

        c = MetadataCache(db_path=default_cache_path())
        try:
            assert c.stats()["record_count"] == 0
        finally:
            c.close()

    def test_cmd_cache_path(self, tmp_path, monkeypatch, capsys):
        """Test that 'cache path' prints the database path."""
        monkeypatch.chdir(tmp_path)
        result = main(["cache", "path"])
        assert result == 0
        captured = capsys.readouterr()
        assert captured.out == f"{default_cache_path()}\n"
        assert "kartograf" in default_cache_path().parts

    def test_cmd_cache_no_subcommand(self, capsys):
        """Test that 'cache' without subcommand shows usage."""
        result = main(["cache"])
        assert result == 2
        captured = capsys.readouterr()
        assert "stats" in captured.err and "clear" in captured.err


# =========================================================================
# TestThreadSafety
# =========================================================================


class TestThreadSafety:
    """Tests for threading.Lock protecting write operations."""

    def test_has_write_lock(self, cache):
        """Test that MetadataCache has a threading.Lock for writes."""
        assert hasattr(cache, "_write_lock")
        assert isinstance(cache._write_lock, type(threading.Lock()))

    def test_concurrent_set_record_no_errors(self, cache_path):
        """Test that concurrent set_record calls don't raise errors."""
        cache = MetadataCache(db_path=cache_path)
        errors = []

        def writer(thread_id):
            try:
                for i in range(20):
                    cache.set_record(
                        "nmt",
                        "1m",
                        "EVRF2007",
                        f"sheet-{thread_id}-{i}",
                        {"source": {**SOURCE, "url": f"https://e/{thread_id}/{i}"}},
                    )
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer, args=(t,)) for t in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert cache.stats()["record_count"] == 100
        cache.close()
        assert errors == [], f"Concurrent writes raised errors: {errors}"

    def test_concurrent_set_teryt_no_errors(self, cache_path):
        """Test that concurrent set_teryt calls don't raise errors."""
        cache = MetadataCache(db_path=cache_path)
        errors = []

        def writer(thread_id):
            try:
                for i in range(20):
                    cache.set_teryt(
                        float(thread_id * 1000 + i),
                        float(thread_id * 1000 + i),
                        f"{thread_id:02d}{i:02d}",
                    )
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer, args=(t,)) for t in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        cache.close()
        assert errors == [], f"Concurrent writes raised errors: {errors}"

    def test_concurrent_clear_no_errors(self, cache_path):
        """Test that concurrent clear+write calls don't raise errors."""
        cache = MetadataCache(db_path=cache_path)
        errors = []

        def writer(thread_id):
            try:
                for i in range(10):
                    cache.set_record(
                        "nmt",
                        "1m",
                        "EVRF2007",
                        f"sheet-{thread_id}-{i}",
                        {"no_coverage": True},
                    )
            except Exception as e:
                errors.append(e)

        def clearer():
            try:
                for _ in range(5):
                    cache.clear()
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer, args=(t,)) for t in range(3)]
        threads.append(threading.Thread(target=clearer))
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        cache.close()
        assert errors == [], f"Concurrent operations raised errors: {errors}"

    def test_concurrent_get_record_returns_own_value(self, tmp_path: Path) -> None:
        """Parallel readers on one connection must never see another key's row."""
        cache = MetadataCache(db_path=tmp_path / "c.db")
        for i in range(300):
            cache.set_record(
                "nmt", "1m", "EVRF2007", f"G{i}", {"source": {"url": f"u://G{i}"}}
            )
        errors: list[str] = []

        def worker(seed: int) -> None:
            for k in range(400):
                i = (seed * 37 + k) % 300
                try:
                    got = cache.get_record("nmt", "1m", "EVRF2007", f"G{i}")
                except Exception as e:  # noqa: BLE001 - any exception is a failure here
                    errors.append(f"{type(e).__name__}: {e}")
                    continue
                if got != {"source": {"url": f"u://G{i}"}}:
                    errors.append(f"G{i} -> {got!r}")

        threads = [threading.Thread(target=worker, args=(s,)) for s in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        cache.close()
        assert errors == []

    def test_concurrent_get_sheet_returns_own_payload(self, tmp_path: Path) -> None:
        """Parallel readers of sheet_cache must never see another key's payload."""
        cache = MetadataCache(db_path=tmp_path / "c.db")
        for i in range(300):
            cache.set_sheet("cz_tm33", f"T{i}", {"i": i})
        errors: list[str] = []

        def worker(seed: int) -> None:
            for k in range(200):
                i = (seed * 37 + k) % 300
                try:
                    got = cache.get_sheet("cz_tm33", f"T{i}")
                except Exception as e:  # noqa: BLE001 - any exception is a failure here
                    errors.append(f"{type(e).__name__}: {e}")
                    continue
                if got != {"i": i}:
                    errors.append(f"T{i} -> {got!r}")

        threads = [threading.Thread(target=worker, args=(s,)) for s in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        cache.close()
        assert errors == []


# =========================================================================
# TestWALVerification
# =========================================================================


class TestWALVerification:
    """Tests for WAL journal mode verification."""

    def test_wal_mode_enabled_by_default(self, cache_path):
        """Test that WAL mode is successfully enabled."""
        cache = MetadataCache(db_path=cache_path)
        cache.set_teryt(1.0, 2.0, "1465")  # first write opens the database
        result = cache._conn.execute("PRAGMA journal_mode").fetchone()
        assert result[0] == "wal"
        cache.close()

    def test_a_commit_does_not_wait_for_the_disk(self, cache_path):
        """A plan commits once a sheet: 90 synced commits took 31 s on a hard disk."""
        cache = MetadataCache(db_path=cache_path)
        cache.set_teryt(1.0, 2.0, "1465")
        (level,) = cache._conn.execute("PRAGMA synchronous").fetchone()
        assert level == 1  # NORMAL: in WAL mode only a checkpoint syncs
        cache.close()

    def test_wal_failure_logs_warning(self, cache_path, caplog):
        """Test that a warning is logged when WAL mode fails."""
        real_conn = sqlite3.connect(str(cache_path), check_same_thread=False)

        call_count = 0

        class ConnWrapper:
            """Wraps a real connection, intercepting the first execute call."""

            def __init__(self, conn):
                self._conn = conn

            def execute(self, sql, *args, **kwargs):
                nonlocal call_count
                call_count += 1
                result = self._conn.execute(sql, *args, **kwargs)
                # Intercept the PRAGMA journal_mode call
                if "journal_mode=WAL" in sql:
                    mock_cursor = Mock()
                    mock_cursor.fetchone.return_value = ("delete",)
                    return mock_cursor
                return result

            def commit(self):
                return self._conn.commit()

            def close(self):
                return self._conn.close()

        wrapper = ConnWrapper(real_conn)
        with (
            patch("kartograf.cache.metadata.sqlite3.connect", return_value=wrapper),
            caplog.at_level(logging.WARNING, logger="kartograf.cache.metadata"),
        ):
            cache = MetadataCache(db_path=cache_path)
            cache.set_teryt(1.0, 2.0, "1465")  # first write opens the database
            cache._conn = real_conn  # Restore real conn for cleanup

        assert any(
            "Failed to enable WAL journal mode" in record.message
            for record in caplog.records
        ), (
            f"Expected WAL warning not found in logs: "
            f"{[r.message for r in caplog.records]}"
        )
        real_conn.close()


# =========================================================================
# TestPruneExpired
# =========================================================================


class TestPruneExpired:
    """Tests for expired entry cleanup."""

    def test_prune_expired_removes_old_record_entries(self, cache_path):
        """Test that prune_expired deletes expired record entries."""
        cache = MetadataCache(db_path=cache_path, ttl_seconds=1)
        cache.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})
        cache.set_record("nmt", "1m", "EVRF2007", "B", {"no_coverage": True})

        # Wait for TTL to expire
        time.sleep(1.1)

        # Add a fresh entry that should NOT be pruned
        cache.set_record("nmt", "1m", "EVRF2007", "C", {"no_coverage": True})

        deleted = cache.prune_expired()
        assert deleted == 2

        # Verify: A and B gone, C still there
        count = cache._conn.execute("SELECT COUNT(*) FROM record_cache").fetchone()[0]
        assert count == 1
        assert cache.get_record("nmt", "1m", "EVRF2007", "C") == {"no_coverage": True}
        cache.close()

    def test_prune_expired_removes_old_teryt_entries(self, cache_path):
        """Test that prune_expired deletes expired Wpisy TERYT."""
        cache = MetadataCache(db_path=cache_path, ttl_seconds=1)
        cache.set_teryt(1.0, 2.0, "1234")
        cache.set_teryt(3.0, 4.0, "5678")

        time.sleep(1.1)

        # Add a fresh entry
        cache.set_teryt(5.0, 6.0, "9999")

        deleted = cache.prune_expired()
        assert deleted == 2

        assert (
            cache._conn.execute("SELECT COUNT(*) FROM teryt_cache").fetchone()[0] == 1
        )
        assert cache.get_teryt(5.0, 6.0) == "9999"
        cache.close()

    def test_prune_expired_returns_zero_when_nothing_expired(self, cache):
        """Test that prune_expired returns 0 when no entries are expired."""
        cache.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})
        cache.set_teryt(1.0, 2.0, "1234")
        deleted = cache.prune_expired()
        assert deleted == 0

    def test_prune_expired_returns_zero_on_empty_cache(self, cache):
        """Test that prune_expired returns 0 on empty database."""
        deleted = cache.prune_expired()
        assert deleted == 0

    def test_close_prunes_expired(self, cache_path):
        """Test that close() calls prune_expired before closing."""
        cache = MetadataCache(db_path=cache_path, ttl_seconds=1)
        cache.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})
        cache.set_teryt(1.0, 2.0, "1234")

        time.sleep(1.1)

        # Close should prune expired entries
        cache.close()

        # Re-open and verify entries were pruned
        cache2 = MetadataCache(db_path=cache_path)
        assert cache2.stats()["record_count"] == 0
        assert cache2.stats()["teryt_count"] == 0
        cache2.close()

    def test_get_record_deletes_expired_entry(self, cache_path):
        """Test that get_record opportunistically deletes an expired entry."""
        cache = MetadataCache(db_path=cache_path, ttl_seconds=1)
        cache.set_record("nmt", "1m", "EVRF2007", "A", {"source": SOURCE})

        time.sleep(1.1)

        # get_record returns None and deletes the entry
        result = cache.get_record("nmt", "1m", "EVRF2007", "A")
        assert result is None

        # Verify entry is actually deleted from the database
        count = cache._conn.execute("SELECT COUNT(*) FROM record_cache").fetchone()[0]
        assert count == 0
        cache.close()

    def test_get_teryt_deletes_expired_entry(self, cache_path):
        """Test that get_teryt opportunistically deletes an expired entry."""
        cache = MetadataCache(db_path=cache_path, ttl_seconds=1)
        cache.set_teryt(1.0, 2.0, "1234")

        time.sleep(1.1)

        # get_teryt returns None and deletes the entry
        result = cache.get_teryt(1.0, 2.0)
        assert result is None

        # Verify entry is actually deleted from the database
        count = cache._conn.execute("SELECT COUNT(*) FROM teryt_cache").fetchone()[0]
        assert count == 0
        cache.close()


# =========================================================================
# TestCampaignsCache (ADR-030 h)
# =========================================================================

_CAMP = ("nmt", "1m", "EVRF2007", "N-34-139-C-a-3-1")
_CAMP_PAYLOAD = {"sources": [{"url": "u"}]}


class TestCampaignsCache:
    def test_campaigns_roundtrip_independent_of_record_cache(self, tmp_path):
        c = MetadataCache(tmp_path / "c.db")
        c.set_campaigns(*_CAMP, _CAMP_PAYLOAD)
        assert c.get_campaigns(*_CAMP)["sources"] == [{"url": "u"}]
        assert c.get_record(*_CAMP) is None
        c.close()

    def test_campaigns_key_includes_product_resolution_vcrs(self, tmp_path):
        c = MetadataCache(tmp_path / "c.db")
        c.set_campaigns(*_CAMP, _CAMP_PAYLOAD)
        assert c.get_campaigns("nmpt", "1m", "EVRF2007", _CAMP[3]) is None
        assert c.get_campaigns("nmt", "5m", "EVRF2007", _CAMP[3]) is None
        assert c.get_campaigns("nmt", "1m", "KRON86", _CAMP[3]) is None
        assert c.get_campaigns("nmt", "1m", "EVRF2007", "OTHER") is None
        assert c.get_campaigns(*_CAMP) == _CAMP_PAYLOAD
        c.close()

    def test_campaigns_ttl_expired_is_miss_and_deleted(self, tmp_path, monkeypatch):
        c = MetadataCache(tmp_path / "c.db")
        c.set_campaigns(*_CAMP, _CAMP_PAYLOAD)
        real = time.time
        monkeypatch.setattr(time, "time", lambda: real() + 7 * 86400 + 5)
        assert c.get_campaigns(*_CAMP) is None
        assert c.stats()["campaign_count"] == 0
        c.close()

    def test_campaigns_refresh_reads_miss_but_writes(self, tmp_path):
        path = tmp_path / "c.db"
        c = MetadataCache(path, refresh=True)
        c.set_campaigns(*_CAMP, _CAMP_PAYLOAD)
        assert c.get_campaigns(*_CAMP) is None
        c.close()
        c2 = MetadataCache(path)
        assert c2.get_campaigns(*_CAMP) == _CAMP_PAYLOAD
        c2.close()

    def test_stats_and_clear_and_prune_cover_campaigns(self, tmp_path):
        c = MetadataCache(tmp_path / "c.db", ttl_seconds=1)
        c.set_campaigns(*_CAMP, _CAMP_PAYLOAD)
        c.set_campaigns("nmt", "1m", "EVRF2007", "B", {"no_coverage": True})
        assert c.stats()["campaign_count"] == 2
        c.clear()
        assert c.stats()["campaign_count"] == 0
        c.set_campaigns(*_CAMP, _CAMP_PAYLOAD)
        time.sleep(1.1)
        assert c.prune_expired() == 1
        assert c.stats()["campaign_count"] == 0
        c.close()

    def test_cmd_cache_stats_prints_campaign_entries(
        self, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.chdir(tmp_path)
        c = MetadataCache(db_path=default_cache_path())
        c.set_campaigns(*_CAMP, _CAMP_PAYLOAD)
        c.close()
        assert main(["cache", "stats"]) == 0
        assert "Wpisy kampanii: 1" in capsys.readouterr().out

    def test_concurrent_get_campaigns_returns_own_key(self, tmp_path: Path) -> None:
        cache = MetadataCache(db_path=tmp_path / "c.db")
        for i in range(300):
            cache.set_campaigns(
                "nmt", "1m", "EVRF2007", f"G{i}", {"sources": [{"url": f"u://G{i}"}]}
            )
        errors: list[str] = []

        def worker(seed: int) -> None:
            for k in range(400):
                i = (seed * 37 + k) % 300
                try:
                    got = cache.get_campaigns("nmt", "1m", "EVRF2007", f"G{i}")
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{type(e).__name__}: {e}")
                    continue
                if got != {"sources": [{"url": f"u://G{i}"}]}:
                    errors.append(f"G{i} -> {got!r}")

        threads = [threading.Thread(target=worker, args=(s,)) for s in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        cache.close()
        assert errors == []


class TestMetadataCacheFinalizer:
    """__del__ does not import and does not raise during interpreter finalisation."""

    def test_del_does_not_import_and_does_not_raise(self, tmp_path):
        import builtins

        cache = MetadataCache(db_path=tmp_path / "c.db")

        def no_import(*a, **kw):
            raise ImportError("sys.meta_path is None")

        real_import = builtins.__import__
        builtins.__import__ = no_import
        try:
            cache.__del__()  # does not raise
        finally:
            builtins.__import__ = real_import

    def test_del_swallows_close_error(self):
        class Boom:
            def close(self):
                raise sqlite3.ProgrammingError("closed")

        cache = MetadataCache.__new__(MetadataCache)
        cache._conn = Boom()
        cache.__del__()

    def test_del_without_conn_attribute(self):
        MetadataCache.__new__(MetadataCache).__del__()


# =========================================================================
# TestLazyOpen - the database is created only on the first write
# =========================================================================


class TestLazyOpen:
    """Construction, reads, stats/clear/close do not create the database file."""

    def test_constructor_does_not_create_file(self, cache_path):
        c = MetadataCache(db_path=cache_path)
        assert not cache_path.exists()
        assert c._conn is None
        c.close()
        assert not cache_path.exists()

    def test_reads_on_missing_file_miss_without_creating(self, cache_path):
        c = MetadataCache(db_path=cache_path)
        assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
        assert c.get_campaigns("nmt", "1m", "EVRF2007", SHEET) is None
        assert c.get_teryt(1.0, 2.0) is None
        assert c.get_sheet("cz_sm5", "CTES96") is None
        assert not cache_path.exists()
        c.close()

    def test_stats_on_missing_file_is_zero_without_creating(self, cache_path):
        c = MetadataCache(db_path=cache_path)
        st = c.stats()
        assert st == {
            "record_count": 0,
            "campaign_count": 0,
            "teryt_count": 0,
            "sheet_count": 0,
            "index_area_count": 0,
            "atom_feed_count": 0,
            "db_size_bytes": 0,
            "db_path": str(cache_path),
            "db_exists": False,
            "error": None,
        }
        assert not cache_path.exists()
        c.close()

    def test_management_on_missing_file_is_noop(self, cache_path):
        c = MetadataCache(db_path=cache_path)
        c.clear()
        c.vacuum()
        assert c.prune_expired() == 0
        c.close()
        assert list(cache_path.parent.iterdir()) == []

    @pytest.mark.parametrize(
        ("setter", "getter", "expected"),
        [
            (
                lambda c: c.set_record("nmt", "1m", "EVRF2007", SHEET, {"a": 1}),
                lambda c: c.get_record("nmt", "1m", "EVRF2007", SHEET),
                {"a": 1},
            ),
            (
                lambda c: c.set_campaigns("nmt", "1m", "EVRF2007", SHEET, {"b": 2}),
                lambda c: c.get_campaigns("nmt", "1m", "EVRF2007", SHEET),
                {"b": 2},
            ),
            (
                lambda c: c.set_teryt(1.0, 2.0, "1465"),
                lambda c: c.get_teryt(1.0, 2.0),
                "1465",
            ),
            (
                lambda c: c.set_sheet("cz_sm5", "CTES96", {"c": 3}),
                lambda c: c.get_sheet("cz_sm5", "CTES96"),
                {"c": 3},
            ),
        ],
        ids=["record", "campaigns", "teryt", "sheet"],
    )
    def test_first_write_creates_file_and_next_read_hits(
        self, cache_path, setter, getter, expected
    ):
        c = MetadataCache(db_path=cache_path)
        assert getter(c) is None
        setter(c)
        assert cache_path.exists()
        assert getter(c) == expected
        c.close()
        c2 = MetadataCache(db_path=cache_path)
        try:
            assert getter(c2) == expected
            assert c2.stats()["db_exists"] is True
        finally:
            c2.close()

    def test_read_sees_file_created_later_by_other_instance(self, cache_path):
        reader = MetadataCache(db_path=cache_path)
        assert reader.get_record("nmt", "1m", "EVRF2007", SHEET) is None
        writer = MetadataCache(db_path=cache_path)
        writer.set_record("nmt", "1m", "EVRF2007", SHEET, {"a": 1})
        writer.close()
        try:
            assert reader.get_record("nmt", "1m", "EVRF2007", SHEET) == {"a": 1}
        finally:
            reader.close()

    def test_refresh_reads_miss_and_write_creates_file(self, cache_path):
        c = MetadataCache(db_path=cache_path, refresh=True)
        assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
        assert not cache_path.exists()
        c.set_record("nmt", "1m", "EVRF2007", SHEET, {"a": 1})
        assert cache_path.exists()
        assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
        c.close()
        normal = MetadataCache(db_path=cache_path)
        try:
            assert normal.get_record("nmt", "1m", "EVRF2007", SHEET) == {"a": 1}
        finally:
            normal.close()

    def test_concurrent_first_writes_open_one_connection(
        self, cache_path: Path
    ) -> None:
        """Several threads make the first write at once: one connection, all rows."""
        c = MetadataCache(db_path=cache_path)
        real_connect = sqlite3.connect
        connects = []

        def counting_connect(*a, **kw):
            connects.append(a)
            time.sleep(0.05)  # widen the window for a second opener
            return real_connect(*a, **kw)

        barrier = threading.Barrier(8)
        errors: list[Exception] = []

        def writer(t: int) -> None:
            try:
                barrier.wait()
                for i in range(10):
                    c.set_record("nmt", "1m", "EVRF2007", f"S{t}-{i}", {"t": t})
            except Exception as e:  # noqa: BLE001 - any exception is a failure here
                errors.append(e)

        with patch("kartograf.cache.metadata.sqlite3.connect", counting_connect):
            threads = [threading.Thread(target=writer, args=(t,)) for t in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        try:
            assert errors == []
            assert len(connects) == 1
            assert c.stats()["record_count"] == 80
        finally:
            c.close()

    def test_close_twice_then_reuse_reopens(self, cache_path):
        c = MetadataCache(db_path=cache_path)
        c.set_record("nmt", "1m", "EVRF2007", SHEET, {"a": 1})
        c.close()
        c.close()
        assert c.get_record("nmt", "1m", "EVRF2007", SHEET) == {"a": 1}
        c.close()

    def test_del_without_connection_does_not_raise_or_create(self, cache_path):
        c = MetadataCache(db_path=cache_path)
        c.__del__()
        assert not cache_path.exists()


class TestCLICacheCommandsWithoutDatabase:
    """``kartograf cache path|stats|clear`` never create a missing database."""

    def test_cache_path_does_not_create_db(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        assert main(["cache", "path"]) == 0
        out = capsys.readouterr().out
        assert out == f"{default_cache_path()}\n"
        assert list(tmp_path.iterdir()) == []
        assert not default_cache_path().parent.exists()

    def test_cache_stats_does_not_create_db(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        assert main(["cache", "stats"]) == 0
        out = capsys.readouterr().out
        assert "Wpisy rekordów: 0" in out
        assert "Wpisy kampanii: 0" in out
        assert "Wpisy TERYT: 0" in out
        assert "Wpisy arkuszy: 0" in out
        assert "Rozmiar bazy: - (plik jeszcze nie utworzony)" in out
        assert f"Ścieżka bazy: {default_cache_path()}" in out
        assert list(tmp_path.iterdir()) == []
        assert not default_cache_path().parent.exists()

    def test_cache_clear_does_not_create_db(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        assert main(["cache", "clear", "--yes"]) == 0
        assert "nie ma pliku cache" in capsys.readouterr().out
        assert list(tmp_path.iterdir()) == []
        assert not default_cache_path().parent.exists()


# =========================================================================
# Unreadable database: the cache disables itself, the download goes on
# =========================================================================


def _garbage_db(path: Path) -> None:
    path.write_bytes(b"to nie jest baza SQLite\n" * 200)


def _truncated_db(path: Path) -> None:
    """A valid database (several pages) cut to half of its size."""
    c = MetadataCache(db_path=path)
    for i in range(300):
        c.set_record("nmt", "1m", "EVRF2007", f"G-{i}", {"pad": "x" * 200})
    c.close()
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])


def _unreadable_db(path: Path) -> None:
    c = MetadataCache(db_path=path)
    c.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
    c.close()
    path.chmod(0)


_chmod_denies_access = pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="chmod does not deny access here: root ignores it, on Windows it only "
    "sets the read-only attribute (a file stays readable, a directory writable)",
)

BROKEN_DBS = [
    pytest.param(_garbage_db, id="garbage"),
    pytest.param(_truncated_db, id="truncated"),
    pytest.param(_unreadable_db, id="no-read-permission", marks=_chmod_denies_access),
]


def _cache_warnings(caplog) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if r.name == "kartograf.cache.metadata" and r.levelno == logging.WARNING
    ]


def _exercise_all(c: MetadataCache) -> None:
    """Every public operation of the cache - none may raise."""
    assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
    c.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
    assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
    assert c.get_campaigns("nmt", "1m", "EVRF2007", SHEET) is None
    c.set_campaigns("nmt", "1m", "EVRF2007", SHEET, {"campaigns": []})
    assert c.get_teryt(1.0, 2.0) is None
    c.set_teryt(1.0, 2.0, "1465")
    assert c.get_sheet("cz_sm5", "CTES96") is None
    c.set_sheet("cz_sm5", "CTES96", {"name": "x"})
    st = c.stats()
    assert st["record_count"] == 0
    assert st["error"] is not None
    assert c.prune_expired() == 0
    c.vacuum()
    c.clear()


def _locked(_conn):
    raise sqlite3.OperationalError("database is locked")


class TestUnreadableDatabase:
    """A corrupted/unreadable cache file = work without cache, one warning."""

    @pytest.mark.parametrize("make_broken", BROKEN_DBS)
    def test_operations_do_not_raise_and_warn_once(
        self, cache_path, caplog, make_broken
    ):
        make_broken(cache_path)
        caplog.set_level(logging.WARNING, logger="kartograf.cache.metadata")
        c = MetadataCache(db_path=cache_path)

        _exercise_all(c)
        assert isinstance(c.error, sqlite3.Error)
        warnings = _cache_warnings(caplog)
        assert len(warnings) == 1
        message = warnings[0].getMessage()
        assert "metadata cache unreadable" in message
        assert str(cache_path) in message
        assert str(c.error) in message
        assert "kartograf cache clear" in message

        # later calls stay silent (disabled for the rest of the instance)
        _exercise_all(c)
        c.close()
        assert len(_cache_warnings(caplog)) == 1

    @pytest.mark.parametrize("make_broken", BROKEN_DBS)
    def test_stats_reports_error_without_raising(self, cache_path, make_broken):
        make_broken(cache_path)
        c = MetadataCache(db_path=cache_path, on_disabled=lambda _m: None)
        st = c.stats()
        c.close()
        assert st["db_exists"] is True
        assert st["error"] == str(c.error)
        assert (st["record_count"], st["campaign_count"]) == (0, 0)
        assert (st["teryt_count"], st["sheet_count"]) == (0, 0)

    def test_first_read_error_disables_cache(self, cache_path, caplog):
        """A read that fails AFTER a successful open also disables the cache."""
        c = MetadataCache(db_path=cache_path)
        c.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
        assert c._conn is not None
        c._conn.execute("DROP TABLE record_cache")
        caplog.set_level(logging.WARNING, logger="kartograf.cache.metadata")

        assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
        assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
        # intact tables are off too: disabled for the rest of the instance
        c.set_teryt(1.0, 2.0, "1465")
        assert c.get_teryt(1.0, 2.0) is None
        c.close()
        assert len(_cache_warnings(caplog)) == 1

    def test_on_disabled_callback_replaces_logger(self, cache_path, caplog):
        _garbage_db(cache_path)
        caplog.set_level(logging.WARNING, logger="kartograf.cache.metadata")
        seen = []
        c = MetadataCache(db_path=cache_path, on_disabled=seen.append)

        _exercise_all(c)
        _exercise_all(c)
        c.close()

        assert len(seen) == 1
        assert seen[0].startswith(f"metadata cache unreadable ({cache_path})")
        assert _cache_warnings(caplog) == []

    def test_locked_database_disables_with_lock_message(
        self, cache_path, caplog, monkeypatch
    ):
        """``database is locked``: same disabled state, no advice to delete."""
        monkeypatch.setattr(MetadataCache, "_create_tables", staticmethod(_locked))
        caplog.set_level(logging.WARNING, logger="kartograf.cache.metadata")
        c = MetadataCache(db_path=cache_path)

        c.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
        assert c.get_record("nmt", "1m", "EVRF2007", SHEET) is None
        c.close()

        warnings = _cache_warnings(caplog)
        assert len(warnings) == 1
        message = warnings[0].getMessage()
        assert "locked by another process" in message
        assert "delete the file" not in message

    @pytest.mark.parametrize("make_broken", BROKEN_DBS)
    def test_many_threads_one_warning(self, cache_path, caplog, make_broken):
        make_broken(cache_path)
        caplog.set_level(logging.WARNING, logger="kartograf.cache.metadata")
        c = MetadataCache(db_path=cache_path)
        errors = []
        start = threading.Barrier(8)

        def worker(i: int) -> None:
            try:
                start.wait()
                for j in range(20):
                    sheet = f"G-{i}-{j}"
                    assert c.get_record("nmt", "1m", "EVRF2007", sheet) is None
                    c.set_record("nmt", "1m", "EVRF2007", sheet, {"i": i})
                    c.get_teryt(float(i), float(j))
            except BaseException as e:  # noqa: BLE001 - reported below
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        c.close()

        assert errors == []
        assert len(_cache_warnings(caplog)) == 1


class TestCLICacheCommandsUnreadable:
    """``kartograf cache stats|clear|path`` with an unreadable database file."""

    @staticmethod
    def _db(_tmp_path: Path) -> Path:
        """The default cache file; its directory is made for the broken file."""
        path = default_cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @pytest.mark.parametrize("make_broken", BROKEN_DBS)
    def test_clear_removes_unreadable_file_with_wal_shm(
        self, tmp_path, monkeypatch, capsys, make_broken
    ):
        monkeypatch.chdir(tmp_path)
        db = self._db(tmp_path)
        make_broken(db)
        Path(f"{db}-wal").write_bytes(b"x")
        Path(f"{db}-shm").write_bytes(b"x")

        assert main(["cache", "clear", "--yes"]) == 0

        captured = capsys.readouterr()
        assert captured.out == f"Usunięto nieczytelny plik cache: {db}\n"
        assert captured.err == ""
        assert list(db.parent.iterdir()) == []
        # the regular path works again: a fresh database is created
        c = MetadataCache(db_path=db)
        c.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
        assert c.get_record("nmt", "1m", "EVRF2007", SHEET) == {"source": SOURCE}
        c.close()

    @_chmod_denies_access
    def test_clear_without_delete_permission_is_error(
        self, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.setenv("KARTOGRAF_CACHE_DIR", str(tmp_path / "ro"))
        db = self._db(tmp_path)
        _garbage_db(db)
        db.parent.chmod(0o500)
        try:
            rc = main(["cache", "clear", "--yes"])
        finally:
            db.parent.chmod(0o700)

        assert rc == 8
        err = capsys.readouterr().err
        assert f"Error: nie można usunąć nieczytelnego pliku cache {db}" in err
        assert db.exists()

    def test_clear_locked_database_is_error_and_keeps_file(
        self, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.chdir(tmp_path)
        db = self._db(tmp_path)
        c = MetadataCache(db_path=db)
        c.set_record("nmt", "1m", "EVRF2007", SHEET, {"source": SOURCE})
        c.close()
        monkeypatch.setattr(MetadataCache, "_create_tables", staticmethod(_locked))

        assert main(["cache", "clear", "--yes"]) == 8

        err = capsys.readouterr().err
        assert "Error: cache zablokowany przez inny proces" in err
        assert db.exists()

    @pytest.mark.parametrize("make_broken", BROKEN_DBS)
    def test_stats_prints_readable_error(
        self, tmp_path, monkeypatch, capsys, make_broken
    ):
        monkeypatch.chdir(tmp_path)
        db = self._db(tmp_path)
        make_broken(db)

        assert main(["cache", "stats"]) == 8

        captured = capsys.readouterr()
        assert captured.out == ""
        lines = without_error_document(captured.err).splitlines()
        assert len(lines) == 1
        assert lines[0].startswith(f"Error: cache nieczytelny: {db} (")
        assert lines[0].endswith("- użyj `kartograf cache clear`")
        assert "DatabaseError" not in captured.err
        assert db.exists()

    @pytest.mark.parametrize("make_broken", BROKEN_DBS)
    def test_path_works(self, tmp_path, monkeypatch, capsys, make_broken):
        monkeypatch.chdir(tmp_path)
        db = self._db(tmp_path)
        make_broken(db)

        assert main(["cache", "path"]) == 0

        captured = capsys.readouterr()
        assert captured.out == f"{db}\n"
        assert captured.err == ""


class TestIndexAreaCache:
    """``index_area_cache``: payloads of the availability report under a key
    built by the caller (index records, feature types, land masks)."""

    KEY = "wfs|https://example/WFS/Skorowidze|gugik:SkorowidzNMT2025|1,2,3,4"
    PAYLOAD = [{"sheet": "N-34-130-D-d-2-4", "footprint": [[1.5, 2.5], [3.0, 4.0]]}]

    def test_round_trip_and_replace(self, tmp_path):
        cache = MetadataCache(tmp_path / "cache.db")
        assert cache.get_index_area(self.KEY) is None

        cache.set_index_area(self.KEY, self.PAYLOAD)
        assert cache.get_index_area(self.KEY) == self.PAYLOAD
        assert cache.get_index_area(self.KEY + "x") is None
        cache.set_index_area(self.KEY, ["other"])
        assert cache.get_index_area(self.KEY) == ["other"]
        assert cache.stats()["index_area_count"] == 1
        cache.close()

    def test_expired_entry_is_a_miss_and_pruned(self, tmp_path):
        """An entry as old as the TTL is expired for the reader and for the cleaning."""
        cache = MetadataCache(tmp_path / "cache.db", ttl_seconds=60)
        with patch("time.time", return_value=1000.0):
            cache.set_index_area(self.KEY, self.PAYLOAD)
            cache.set_index_area("prg|1,2,3,4", {"country": [], "water": []})

        with patch("time.time", return_value=1060.0):
            assert cache.get_index_area(self.KEY) is None
            assert cache.prune_expired() == 1  # the second entry
        assert cache.stats()["index_area_count"] == 0
        cache.close()

    def test_refresh_reads_miss_and_writes_replace(self, tmp_path):
        path = tmp_path / "cache.db"
        cache = MetadataCache(path)
        cache.set_index_area(self.KEY, self.PAYLOAD)
        forced = MetadataCache(path, refresh=True)

        assert forced.get_index_area(self.KEY) is None
        forced.set_index_area(self.KEY, ["fresh"])
        assert cache.get_index_area(self.KEY) == ["fresh"]
        forced.close()
        cache.close()

    def test_clear_removes_entries(self, tmp_path):
        cache = MetadataCache(tmp_path / "cache.db")
        cache.set_index_area(self.KEY, self.PAYLOAD)

        cache.clear()

        assert cache.get_index_area(self.KEY) is None
        cache.close()

    def test_database_of_older_version_gets_the_table(self, tmp_path):
        """A cache file written before 0.8.0 (no ``index_area_cache``) is
        read and written without errors - the table is created on open."""
        path = tmp_path / "cache.db"
        conn = sqlite3.connect(path)
        conn.execute(
            "CREATE TABLE record_cache (godlo TEXT NOT NULL, resolution TEXT NOT "
            "NULL, vertical_crs TEXT NOT NULL, product TEXT NOT NULL, payload TEXT "
            "NOT NULL, cached_at REAL NOT NULL, PRIMARY KEY (godlo, resolution, "
            "vertical_crs, product))"
        )
        conn.commit()
        conn.close()
        cache = MetadataCache(path, strict=True)

        assert cache.get_index_area(self.KEY) is None
        cache.set_index_area(self.KEY, self.PAYLOAD)
        assert cache.get_index_area(self.KEY) == self.PAYLOAD
        cache.close()


_RECORD_KEY = ("nmt", "1m", "EVRF2007", SHEET)
_AREA = BBox(1, 2, 3, 4, "EPSG:2180")
# (write an entry, read it: truthy = a hit) for every reader of the cache.
_READERS = {
    "record": (
        lambda c: c.set_record(*_RECORD_KEY, {"source": {"url": "https://x"}}),
        lambda c: c.get_record(*_RECORD_KEY),
    ),
    "campaigns": (
        lambda c: c.set_campaigns(*_RECORD_KEY, {"sources": []}),
        lambda c: c.get_campaigns(*_RECORD_KEY),
    ),
    "teryt": (
        lambda c: c.set_teryt(1.0, 2.0, "1261"),
        lambda c: c.get_teryt(1.0, 2.0),
    ),
    "teryt area": (
        lambda c: c.set_teryts_for_bbox(_AREA, ["1261"]),
        lambda c: c.get_teryts_for_bbox(_AREA),
    ),
    "sheet": (
        lambda c: c.set_sheet("sm5", "CTES86", {"sheet": "CTES86"}),
        lambda c: c.get_sheet("sm5", "CTES86"),
    ),
    "index area": (
        lambda c: c.set_index_area(TestIndexAreaCache.KEY, ["feature"]),
        lambda c: c.get_index_area(TestIndexAreaCache.KEY),
    ),
    "index area keys": (
        lambda c: c.set_index_area(TestIndexAreaCache.KEY, ["feature"]),
        lambda c: c.index_area_keys("wfs|"),
    ),
    "atom feed": (
        lambda c: c.set_atom_entries("feed", '"etag"', {"entry": {}}),
        lambda c: c.get_atom_entries("feed"),
    ),
}


class TestRefreshTtl:
    """``refresh_ttl_seconds`` (ADR-056): refresh mode reads an entry younger
    than it - what asking again would give - and misses an older one, which
    stays for the reads of the normal mode."""

    @pytest.mark.parametrize(("write", "read"), _READERS.values(), ids=_READERS)
    def test_refresh_reads_only_entries_younger_than_its_ttl(
        self, tmp_path, write, read
    ):
        path = tmp_path / "cache.db"
        normal = MetadataCache(path)
        write(normal)
        written = time.time()
        recent = MetadataCache(path, refresh=True, refresh_ttl_seconds=60)
        forced = MetadataCache(path, refresh=True)

        with patch("time.time", return_value=written + 59):
            assert read(recent)
            assert not read(forced)
        with patch("time.time", return_value=written + 61):
            assert not read(recent)
            assert read(normal)
        for cache in (normal, recent, forced):
            cache.close()

    def test_index_area_keys_of_a_prefix_newest_first_within_the_ttl(self, tmp_path):
        cache = MetadataCache(tmp_path / "cache.db", ttl_seconds=60)
        first = time.time()
        for offset, key in (
            (0, "wfs|a|t|1,2,3,4"),
            (10, "wfs|a|t|5,6,7,8"),
            (20, "wfs|b|t|1,2,3,4"),
        ):
            with patch("time.time", return_value=first + offset):
                cache.set_index_area(key, [])

        with patch("time.time", return_value=first + 30):
            assert cache.index_area_keys("wfs|a|") == [
                "wfs|a|t|5,6,7,8",
                "wfs|a|t|1,2,3,4",
            ]
        with patch("time.time", return_value=first + 65):
            assert cache.index_area_keys("wfs|a|") == ["wfs|a|t|5,6,7,8"]
        cache.close()
