"""A damaged stored file is not reported as good.

Every read compares its size with the sidecar's; its bytes are compared only when the
same file has just been fetched again.
"""

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from kartograf import BrokenVersionError
from kartograf.cli import main
from kartograf.download.manager import DownloadManager
from kartograf.download.versions import (
    VersionRef,
    commit_version,
    list_versions,
    new_incoming_dir,
    newest_version,
    read_content,
    read_version,
)
from kartograf.exceptions import DownloadError
from tests.integration.test_manager_campaigns import G, c14_fake
from tests.unit.test_fetch import E1, Source, make_slot, run, seed


@pytest.fixture
def store(tmp_path):
    """Two flights of one sheet: the newest is linked."""
    root = tmp_path / "store"
    manager = DownloadManager(provider=c14_fake(), root=root, all_campaigns=True)
    assert manager.download_sheet(G).succeeded
    return root


def _sidecar(data):
    return Path(f"{data}.meta.json")


def _versions(root):
    return sorted(p for p in root.rglob("versions/**/*.asc"))


def _cut(data):
    data.write_bytes(data.read_bytes()[:-1])


def _spoil(data):
    """Change one byte: the size stays."""
    body = data.read_bytes()
    data.write_bytes(bytes([body[0] ^ 1]) + body[1:])


def _link(root):
    (link,) = (
        p for p in root.rglob("*.asc") if not {"versions", "full_sheet"} & {*p.parts}
    )
    return link


def _download(store, *flags):
    fake = c14_fake()
    argv = ["elevation", "download", "--product", "nmt", "--sheet", G]
    argv += ["--resolution", "1m", "--vertical-crs", "EVRF2007"]
    with patch(
        "kartograf.download.data._create_provider_and_storage",
        return_value=(fake, None),
    ):
        return main([*argv, "--root", str(store), "--json", *flags]), fake


def test_a_plain_download_names_the_damaged_file_and_asks_nothing(store, capsys):
    newest = _versions(store)[-1]
    _cut(newest)
    before = newest.read_bytes()

    code, fake = _download(store)

    (item,) = json.loads(capsys.readouterr().out)["items"]
    assert code != 0 and fake.downloads == []
    assert (item["code"], item["reason"]) == ("data_error", "broken_version")
    assert newest.read_bytes() == before


def test_the_plan_does_not_call_a_damaged_file_current(store, capsys):
    _cut(_versions(store)[-1])

    code, fake = _download(store, "--check")

    error = json.loads(capsys.readouterr().err)
    assert (code, error["details"]["reason"]) == (7, "broken_version")
    assert fake.downloads == []


@pytest.mark.parametrize("mode", ["--force", "--upgrade"])
@pytest.mark.parametrize("damage", ["size", "sidecar"])
def test_the_fetched_bytes_replace_a_damaged_version(store, capsys, damage, mode):
    older, newest = _versions(store)[0], _versions(store)[-1]
    good, other = newest.read_bytes(), older.read_bytes()
    if damage == "size":
        _cut(newest)
    else:
        _sidecar(newest).write_text("{")

    code, fake = _download(store, mode)

    (file,) = json.loads(capsys.readouterr().out)["result"]["files"]
    assert (code, len(fake.downloads), file["status"]) == (0, 1, "new")
    assert newest.read_bytes() == good and older.read_bytes() == other
    assert _link(store).samefile(newest)
    assert read_version(newest.parent, newest.name) is not None
    assert _download(store)[0] == 0


def test_an_older_damaged_flight_stops_only_a_request_for_it(store):
    _cut(_versions(store)[0])
    fake = c14_fake()

    assert DownloadManager(provider=fake, root=store).download_sheet(G).local == [G]
    with pytest.raises(BrokenVersionError):
        DownloadManager(provider=fake, root=store, all_campaigns=True).download_sheet(G)
    assert fake.downloads == []


@pytest.mark.parametrize("update", ["upgrade", "force"])
def test_a_file_with_an_http_signal_is_repaired_the_same_way(tmp_path, update):
    slot = make_slot(tmp_path)
    data = seed(slot).version_path
    meta = json.loads(_sidecar(data).read_text())
    _sidecar(data).write_text(json.dumps({**meta, "size_bytes": 99}))
    src = Source(b"abc", E1, head=E1)

    with pytest.raises(BrokenVersionError):
        run(slot, src)
    assert src.downloads == 0
    result = run(slot, src, update)

    assert (result.status, src.downloads) == ("new", 1)
    assert run(slot, src).status == "local"


def _commit(root, body, day, *, fails=False, source="downloaded"):
    staged = new_incoming_dir(root) / "a.gpkg"
    staged.write_bytes(body)

    def write(data, version, digest):
        if fails:
            raise OSError("disk full")
        meta = {
            "sha256": digest.sha256,
            "size_bytes": digest.size_bytes,
            "downloaded_at": f"{day}T10:00:00+00:00",
            "extra": {"version": version.to_extra()},
        }
        with open(_sidecar(data), "x", encoding="utf-8") as file:
            json.dump(meta, file)

    digest = read_content(staged, ext="gpkg", coverage=False)
    ref = VersionRef(day, source)
    return commit_version(staged, root, "a.gpkg", ref, digest, write)


def test_force_replaces_a_file_damaged_without_a_change_of_size(store, capsys):
    newest = _versions(store)[-1]
    good = newest.read_bytes()
    _spoil(newest)

    code, _ = _download(store, "--force")

    (file,) = json.loads(capsys.readouterr().out)["result"]["files"]
    assert (code, file["status"]) == (0, "new")
    assert newest.read_bytes() == good and _link(store).samefile(newest)


def test_a_spoiled_file_is_no_source_of_a_version_of_another_day(tmp_path):
    """The bytes come from the staged file, not by a hardlink to the spoiled one."""
    _spoil(_commit(tmp_path, b"whole", "2026-12-01").path)

    again = _commit(tmp_path, b"whole", "2026-12-02")

    assert again.status == "new" and again.path.read_bytes() == b"whole"
    assert _commit(tmp_path, b"whole", "2026-12-03").status == "unchanged"


def test_a_sound_older_copy_repairs_a_spoiled_newer_one(tmp_path):
    _commit(tmp_path, b"whole", "2026-12-01", source="campaign")
    newer = _commit(tmp_path, b"whole", "2026-12-02", source="campaign").path
    newer.unlink()  # a hardlink of the older one
    newer.write_bytes(b"whole")
    _spoil(newer)

    again = _commit(tmp_path, b"whole", "2026-12-02", source="campaign")

    assert again.path == newer and newer.read_bytes() == b"whole"
    assert read_version(newer.parent, newer.name) is not None


def test_an_older_copy_of_the_bytes_does_not_stand_for_a_damaged_newer_version(
    tmp_path,
):
    _commit(tmp_path, b"first", "2026-12-01")
    _cut(_commit(tmp_path, b"second", "2026-12-02").path)

    again = _commit(tmp_path, b"first", "2026-12-03")

    assert again.status == "relabeled"
    newest = newest_version(list_versions(tmp_path, "a.gpkg"))
    assert newest is not None and newest.path == again.path


def test_a_repair_that_fails_half_way_does_not_make_the_file_look_good(tmp_path):
    data = _commit(tmp_path, b"whole", "2026-12-01").path
    _cut(data)

    with pytest.raises(DownloadError):
        _commit(tmp_path, b"whole", "2026-12-01", fails=True)

    assert read_version(data.parent, data.name) is None
    assert _commit(tmp_path, b"whole", "2026-12-01").path == data
    assert data.read_bytes() == b"whole" and read_version(data.parent, data.name)


def test_a_repair_never_leaves_the_version_without_its_file(tmp_path, monkeypatch):
    """A process that repairs the same version at that moment always finds a file."""
    data = _commit(tmp_path, b"whole", "2026-12-01").path
    data.write_bytes(b"cut")
    link, there = os.link, []

    def watched(source, target):
        there.append(data.exists())
        link(source, target)

    monkeypatch.setattr(os, "link", watched)

    assert _commit(tmp_path, b"whole", "2026-12-01").status == "new"
    assert there and all(there)
    assert data.read_bytes() == b"whole"
    assert sorted(p.name for p in data.parent.iterdir()) == [
        "a.gpkg",
        "a.gpkg.meta.json",
    ]
