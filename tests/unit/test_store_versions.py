"""Which version is current, and what a broken one does (DAT-8.2, ADR-075)."""

import json
import os
import shutil
import time
from unittest.mock import patch

import pytest

from kartograf import BrokenVersionError, current_version, iter_store
from kartograf.cli.commands import main
from kartograf.download.links import ensure_link
from kartograf.download.manager import DownloadManager
from kartograf.download.versions import (
    BrokenVersion,
    LocalVersion,
    VersionRef,
    commit_version,
    list_versions,
    new_incoming_dir,
    newest_or_broken,
    read_content,
    scan_versions,
    version_key,
)
from kartograf.exceptions import DownloadError
from kartograf.store_documents import list_store_entries
from tests.integration.test_manager_campaigns import G, c14_fake

VARIANT = ["--resolution", "1m", "--vertical-crs", "EVRF2007"]


@pytest.fixture
def store(tmp_path):
    """Two flights of one sheet: the newest is current and linked."""
    manager = DownloadManager(
        provider=c14_fake(), root=tmp_path / "store", all_campaigns=True
    )
    assert manager.download_sheet(G).succeeded
    return tmp_path / "store"


def _entries(root):
    (segment,) = {entry.segment for entry in iter_store(root)}
    return list_store_entries(root, segment=segment, limit=50).entries


def _file(entry):
    return {
        "segment": entry.segment,
        "hierarchy": entry.hierarchy,
        "name": entry.name,
    }


def _age(directory):
    """Let the directory be older than a version that is being written."""
    past = time.time() - 3600
    os.utime(directory, (past, past))


def _damage(directory, name, problem):
    data, sidecar = directory / name, directory / f"{name}.meta.json"
    if problem == "no_data":
        data.unlink()
    elif problem == "no_sidecar":
        sidecar.unlink()
    elif problem == "invalid_sidecar":
        sidecar.write_text("{")
    elif problem == "sha256_mismatch":
        meta = json.loads(sidecar.read_text("utf-8"))
        sidecar.write_text(json.dumps({**meta, "sha256": "0" * 64}))
    else:
        data.write_bytes(data.read_bytes()[:-1])
    _age(directory)


def _versions(root):
    return [entry for entry in _entries(root) if entry.kind == "version"]


def test_the_list_names_the_current_version_and_checks_the_link(store, capsys):
    versions = _versions(store)
    current = [entry for entry in versions if entry.current]

    assert len(versions) > 1 and [e.current for e in versions].count(True) == 1
    assert current[0].label == max(entry.label for entry in versions)
    assert current_version(store, **_file(current[0])) == current[0].path
    (link,) = [entry for entry in _entries(store) if entry.kind == "link"]
    assert link.current is True

    # the link holds another version: the answer stays, the list says so
    older = next(entry for entry in versions if not entry.current)
    link.path.unlink()
    (older_version,) = [
        v
        for v in list_versions(older.path.parent.parent, older.name)
        if v.path == older.path
    ]
    ensure_link(link.path, older.path, version_key(older_version))
    (stale,) = [entry for entry in _entries(store) if entry.kind == "link"]
    assert stale.current is False
    assert current_version(store, **_file(older)) == current[0].path
    argv = ["store", "list", "--root", str(store), "--segment", older.segment]
    assert main([*argv, "--limit", "9", "--lang", "en"]) == 0
    out = capsys.readouterr().out
    assert out.count("(current)") == 1 and out.count("(not the current version)") == 1


@pytest.mark.parametrize(
    "problem",
    ["no_data", "no_sidecar", "invalid_sidecar", "sha256_mismatch", "size_mismatch"],
)
def test_a_broken_current_version_is_an_error_not_an_older_one(store, problem):
    (current,) = [entry for entry in _versions(store) if entry.current]
    _damage(current.path.parent, current.name, problem)

    with pytest.raises(BrokenVersionError) as caught:
        current_version(store, **_file(current))

    assert (caught.value.code, caught.value.reason) == ("data_error", "broken_version")
    assert (caught.value.path, caught.value.problem) == (current.path.parent, problem)
    assert not any(e.current for e in _versions(store) if e.path != current.path)


def test_an_older_broken_version_does_not_stop_anything(store):
    versions = _versions(store)
    older = min(versions, key=lambda entry: entry.label)
    _damage(older.path.parent, older.name, "invalid_sidecar")

    (current,) = [entry for entry in versions if entry.current]
    assert current_version(store, **_file(current)) == current.path


def test_a_version_being_written_is_not_broken_yet(store):
    (current,) = [entry for entry in _versions(store) if entry.current]
    current.path.with_name(f"{current.name}.meta.json").unlink()

    found = current_version(store, **_file(current))

    assert found is not None and found != current.path


def test_a_file_without_a_version_has_no_current_one(store):
    (current, *_) = _versions(store)

    assert current_version(store, **{**_file(current), "name": "none.asc"}) is None


def test_a_download_of_a_broken_sheet_fails_alone_and_says_why(store, capsys):
    """The default mode kept the older version without a word."""
    (current,) = [entry for entry in _versions(store) if entry.current]
    _damage(current.path.parent, current.name, "invalid_sidecar")
    fake = c14_fake()
    argv = ["elevation", "download", "--product", "nmt", "--sheet", G, *VARIANT]
    with patch(
        "kartograf.download.data._create_provider_and_storage",
        return_value=(fake, None),
    ):
        code = main([*argv, "--root", str(store), "--json"])
        document = json.loads(capsys.readouterr().out or "{}")
        shutil.rmtree(current.path.parent)  # what the hint asks for
        repaired = main([*argv, "--root", str(store), "--upgrade", "--json"])

    assert code != 0 and repaired == 0
    if document:
        (item,) = [i for i in document["items"] if i["status"] == "failed"]
        assert (item["code"], item["reason"]) == ("data_error", "broken_version")


def _download(store, *flags):
    fake = c14_fake()
    argv = ["elevation", "download", "--product", "nmt", "--sheet", G, *VARIANT]
    with patch(
        "kartograf.download.data._create_provider_and_storage",
        return_value=(fake, None),
    ):
        return main([*argv, "--root", str(store), "--json", *flags]), fake


@pytest.mark.parametrize("problem", ["size_mismatch", "invalid_sidecar"])
def test_a_plain_download_does_not_pass_a_damaged_campaign_as_good(
    store, capsys, problem
):
    """The newest campaign is the current version: its label alone was enough."""
    (current,) = [entry for entry in _versions(store) if entry.current]
    linked = next(e.path for e in _entries(store) if e.kind == "link")
    _damage(current.path.parent, current.name, problem)
    before = current.path.read_bytes()

    code, fake = _download(store)

    (item,) = json.loads(capsys.readouterr().out)["items"]
    assert code != 0 and fake.downloads == []
    assert (item["status"], item["code"]) == ("failed", "data_error")
    assert item["reason"] == "broken_version"
    assert current.path.read_bytes() == before and linked.samefile(current.path)


@pytest.mark.parametrize("mode", ["--force", "--upgrade"])
@pytest.mark.parametrize("problem", ["size_mismatch", "invalid_sidecar"])
def test_the_fetched_bytes_replace_a_damaged_version(store, capsys, problem, mode):
    (current,) = [entry for entry in _versions(store) if entry.current]
    (link,) = [entry for entry in _entries(store) if entry.kind == "link"]
    good = current.path.read_bytes()
    others = {e.path: e.path.read_bytes() for e in _versions(store) if not e.current}
    _damage(current.path.parent, current.name, problem)

    code, fake = _download(store, mode)

    report = json.loads(capsys.readouterr().out)
    assert code == 0 and len(fake.downloads) == 1
    assert [item["status"] for item in report["items"]] == ["ok"]
    assert [file["status"] for file in report["result"]["files"]] == ["new"]
    assert current_version(store, **_file(current)) == current.path
    assert current.path.read_bytes() == good == link.path.read_bytes()
    assert link.path.samefile(current.path)
    assert {path: path.read_bytes() for path in others} == others
    assert _download(store)[0] == 0  # and the next plain download has a good file


def test_the_list_names_a_version_of_another_size(store):
    for entry in _versions(store):
        _damage(entry.path.parent, entry.name, "size_mismatch")

    problems = [entry for entry in _entries(store) if entry.kind == "problem"]

    assert {entry.problem for entry in problems} == {"size_mismatch"}
    assert [entry.current for entry in problems].count(True) == 1


def test_every_campaign_asked_for_must_be_whole(store):
    """An older broken version is of no matter only to a request for the newest."""
    older = min(_versions(store), key=lambda entry: entry.label)
    _damage(older.path.parent, older.name, "size_mismatch")
    fake = c14_fake()

    with pytest.raises(BrokenVersionError):
        DownloadManager(provider=fake, root=store, all_campaigns=True).download_sheet(G)
    assert DownloadManager(provider=fake, root=store).download_sheet(G).local == [G]
    assert fake.downloads == []


def _spoil(data):
    """Change one byte: the size stays."""
    body = data.read_bytes()
    data.write_bytes(bytes([body[0] ^ 1]) + body[1:])


def _commit(root, body, day, source="downloaded"):
    """Commit ``body`` under the day of its download, as a file without an edition."""
    staged = new_incoming_dir(root) / "a.gpkg"
    staged.write_bytes(body)

    def write(data, version, digest):
        meta = {
            "sha256": digest.sha256,
            "size_bytes": digest.size_bytes,
            "downloaded_at": f"{day}T10:00:00Z",
            "extra": {"version": version.to_extra()},
        }
        with open(f"{data}.meta.json", "x", encoding="utf-8") as file:
            json.dump(meta, file)

    ref = VersionRef(day, source)
    return commit_version(
        staged,
        root,
        "a.gpkg",
        ref,
        read_content(staged, ext="gpkg", coverage=False),
        write,
    )


def test_an_older_copy_of_the_bytes_does_not_stand_for_a_damaged_newer_version(
    tmp_path,
):
    first = _commit(tmp_path, b"first", "2026-12-01")
    second = _commit(tmp_path, b"second", "2026-12-02")
    _damage(second.path.parent, "a.gpkg", "size_mismatch")

    again = _commit(tmp_path, b"first", "2026-12-03")

    assert first.path != again.path and again.status == "relabeled"
    newest = newest_or_broken(*scan_versions(tmp_path, "a.gpkg"))
    assert isinstance(newest, LocalVersion) and newest.path == again.path


def test_a_repair_that_cannot_write_the_sidecar_leaves_the_version_broken(tmp_path):
    """Without a trace of it an older version would become the current one."""
    commit = _commit(tmp_path, b"whole", "2026-12-01")
    _damage(commit.path.parent, "a.gpkg", "size_mismatch")
    staged = new_incoming_dir(tmp_path) / "a.gpkg"
    staged.write_bytes(b"whole")

    def refuse(data, version, digest):
        raise OSError("disk full")

    with pytest.raises(DownloadError):
        commit_version(
            staged,
            tmp_path,
            "a.gpkg",
            VersionRef("2026-12-01", "downloaded"),
            read_content(staged, ext="gpkg", coverage=False),
            refuse,
        )

    _age(commit.path.parent)
    assert isinstance(
        newest_or_broken(*scan_versions(tmp_path, "a.gpkg")), BrokenVersion
    )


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


def test_force_replaces_a_file_damaged_without_a_change_of_size(store, capsys):
    (newest,) = [entry.path for entry in _versions(store) if entry.current]
    good = newest.read_bytes()
    _spoil(newest)

    code, _ = _download(store, "--force")

    (file,) = json.loads(capsys.readouterr().out)["result"]["files"]
    assert (code, file["status"]) == (0, "new")
    assert newest.read_bytes() == good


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
    assert newer in [v.path for v in list_versions(tmp_path, newer.name)]
