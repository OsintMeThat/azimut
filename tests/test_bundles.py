"""Portable case bundles: contents, integrity, encryption and round trip."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import uuid
import zipfile
from contextlib import closing
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from azimut import config, layout
from azimut.api import satellite
from azimut.engine import bundles, entity_images, media as media_engine, sheets as sheet_engine, workqueue
from azimut.workspace import Case


@pytest.fixture()
def bundle_case(tmp_workspace, monkeypatch) -> Case:
    monkeypatch.setattr(workqueue, "start_workers", False)
    case = Case.create("Source case")
    case.create_note("Witness", "", content="# Witness\n")
    (case.trash_dir / "old").mkdir(parents=True)
    (case.trash_dir / "old" / "gone.txt").write_text("gone", encoding="utf-8")
    (case.subdir("media") / ".thumbs").mkdir()
    (case.subdir("media") / ".thumbs" / "cache.jpg").write_bytes(b"cache")
    (case.subdir("media") / ".dl").mkdir()
    (case.subdir("media") / ".dl" / "partial").write_bytes(b"partial")
    case.add_trash_group(
        "old",
        label="Gone",
        type_="note",
        item_count=1,
        size_bytes=4,
        payload={},
    )
    case.enqueue_job("test-pending", payload={"machine": "local"})
    return case


def test_clean_database_closes_every_sqlite_handle(monkeypatch, tmp_path):
    connections: list[SimpleNamespace] = []

    def connect(_path):
        connection = SimpleNamespace(closed=False)
        connection.backup = lambda _target: None
        connection.execute = lambda _sql: None
        connection.commit = lambda: None
        connection.close = lambda: setattr(connection, "closed", True)
        connections.append(connection)
        return connection

    monkeypatch.setattr(bundles.sqlite3, "connect", connect)

    bundles._clean_database(tmp_path / "source.db", tmp_path / "target.db")

    assert len(connections) == 3
    assert all(connection.closed for connection in connections)


def test_plain_bundle_has_ordered_manifests_and_a_clean_database(bundle_case):
    exported = bundles.export_case(bundle_case)

    assert exported.parent == config.bundles_dir()
    assert exported.name.endswith(".azimut.zip")
    with zipfile.ZipFile(exported) as archive:
        names = archive.namelist()
        assert names[0] == bundles.HEADER_NAME
        assert names[-1] == bundles.MANIFEST_NAME
        prefix = f"{bundles.BUNDLE_ROOT}/azimut/"
        assert not any(name.startswith(prefix + ".trash/") for name in names)
        assert not any(name.startswith(prefix + "media/.thumbs/") for name in names)
        assert not any(name.startswith(prefix + "media/.dl/") for name in names)

        manifest = json.loads(archive.read(bundles.MANIFEST_NAME))
        assert [member["path"] for member in manifest["members"]] == names[:-1]

        extracted = config.bundles_dir() / "clean.db"
        member = (
            f"{bundles.BUNDLE_ROOT}/"
            f"{bundle_case.db_path.relative_to(bundle_case.path).as_posix()}"
        )
        extracted.write_bytes(archive.read(member))
    with closing(sqlite3.connect(extracted)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM trash").fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE state IN ('queued', 'running')"
        ).fetchone()[0] == 0


def _machine_strings(*folders: Path) -> set[bytes]:
    """How a folder of this machine would read inside a bundle, raw or JSON-escaped."""
    out = set()
    for folder in folders:
        text = str(folder)
        out |= {text.encode(), json.dumps(text)[1:-1].encode()}
    return out


def _members_naming(bundle: Path, needles: set[bytes]) -> list[str]:
    with zipfile.ZipFile(bundle) as archive:
        return [
            name for name in archive.namelist()
            if any(needle in archive.read(name) for needle in needles)
        ]


def _bundle_jobs(bundle: Path, case: Case) -> int:
    member = f"{bundles.BUNDLE_ROOT}/{case.db_path.relative_to(case.path).as_posix()}"
    extracted = config.bundles_dir() / "jobs-check.db"
    with zipfile.ZipFile(bundle) as archive:
        extracted.write_bytes(archive.read(member))
    with closing(sqlite3.connect(extracted)) as conn:
        count = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    extracted.unlink()
    return count


def test_a_bundle_carries_no_job_and_no_folder_of_this_machine(bundle_case, tmp_path):
    # The first export's finished job, with its output path, sits in the database
    # the second export packs.
    for _ in range(2):
        job = bundles.queue_export(bundle_case)
        workqueue.drain(bundle_case)
    exported = Path(job["payload"]["output"])
    root = config.workspace_root()

    assert _members_naming(exported, _machine_strings(root)) == []
    assert _bundle_jobs(exported, bundle_case) == 0

    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    received = downloads / exported.name
    shutil.copyfile(exported, received)
    imported, _ = bundles.queue_import(received)
    workqueue.drain(imported)
    imported = Case.open(imported.id)
    again = bundles.queue_export(imported)
    workqueue.drain(imported)
    reexported = Path(again["payload"]["output"])

    assert _members_naming(reexported, _machine_strings(root, downloads)) == []
    assert _bundle_jobs(reexported, imported) == 0


def test_an_export_during_a_write_leaves_sqlites_journal_behind(bundle_case):
    writer = sqlite3.connect(bundle_case.db_path, isolation_level=None)
    try:
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("INSERT INTO meta(key, value) VALUES('probe', 'x')")
        companions = [
            bundle_case.db_path.with_name(bundle_case.db_path.name + suffix)
            for suffix in bundles.DB_COMPANIONS
        ]
        assert any(path.exists() for path in companions)
        exported = bundles.export_case(bundle_case)
    finally:
        writer.execute("ROLLBACK")
        writer.close()

    with zipfile.ZipFile(exported) as archive:
        assert [n for n in archive.namelist() if n.endswith(bundles.DB_COMPANIONS)] == []


def test_an_export_during_a_sidecar_write_leaves_the_write_in_flight_behind(bundle_case):
    """A thumbnail job writes `.name.json.<hex>.tmp` and renames it into place; an export meanwhile carries
    neither the half-written file nor a name that went while it was being read (Windows, in CI)."""
    meta = bundle_case.subdir("media") / ".meta"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / ".roof.png.json.e39dd95e409948a29b7a9b709d040e3e.tmp").write_text("{", encoding="utf-8")
    exported = bundles.export_case(bundle_case)
    with zipfile.ZipFile(exported) as archive:
        assert [n for n in archive.namelist() if n.endswith(".tmp")] == []
    # listed, then renamed away before it was looked at: no longer there, so nothing to carry
    gone = meta / "renamed.json"
    assert list(bundles._walk([gone], bundle_case.path, lambda _rel: True)) == []


@pytest.mark.parametrize(
    "method, error",
    [
        ("lstat", FileNotFoundError),
        ("lstat", PermissionError),
        ("stat", FileNotFoundError),
        ("stat", PermissionError),
        ("open", FileNotFoundError),
        ("open", PermissionError),
    ],
)
def test_an_export_waits_out_a_rename_and_keeps_the_file(bundle_case, monkeypatch, method, error):
    """For the instant of a rename Windows says the file is in use or not there. It is
    neither gone nor worth failing the export over, and leaving it out would lose it."""
    meta = bundle_case.subdir("media") / ".meta"
    meta.mkdir(parents=True, exist_ok=True)
    sidecar = meta / "roof.png.json"
    sidecar.write_text('{"kept": true}', encoding="utf-8")

    real = getattr(Path, method)
    misses = [error("mid-rename"), error("mid-rename")]

    def flicker(self, *args, **kwargs):
        if self == sidecar and misses:
            raise misses.pop()
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, method, flicker)
    exported = bundles.export_case(bundle_case)
    assert misses == []
    member = f"{bundles.BUNDLE_ROOT}/{layout.TOOL_DIR}/media/.meta/roof.png.json"
    with zipfile.ZipFile(exported) as archive:
        assert json.loads(archive.read(member)) == {"kept": True}


def test_an_export_keeps_a_file_one_listing_left_out(bundle_case, monkeypatch):
    """Windows can skip a name while a write replaces that file, and nothing would say so."""
    meta = bundle_case.subdir("media") / ".meta"
    meta.mkdir(parents=True, exist_ok=True)
    sidecar = meta / "roof.png.json"
    sidecar.write_text('{"kept": true}', encoding="utf-8")
    real = Path.iterdir
    skipped = []

    def skipping(self):
        for entry in real(self):
            if entry == sidecar and not skipped:
                skipped.append(entry)
                continue
            yield entry

    monkeypatch.setattr(Path, "iterdir", skipping)
    exported = bundles.export_case(bundle_case)
    assert skipped == [sidecar]
    member = f"{bundles.BUNDLE_ROOT}/{layout.TOOL_DIR}/media/.meta/roof.png.json"
    with zipfile.ZipFile(exported) as archive:
        assert member in archive.namelist()


def test_an_export_gives_up_on_a_file_something_keeps_locked(bundle_case, monkeypatch):
    """A file nothing brings back is a real refusal, and the export says so."""
    meta = bundle_case.subdir("media") / ".meta"
    meta.mkdir(parents=True, exist_ok=True)
    sidecar = meta / "roof.png.json"
    sidecar.write_text("{}", encoding="utf-8")
    real = Path.open

    def locked(self, *args, **kwargs):
        if self == sidecar:
            raise PermissionError("locked")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", locked)
    with pytest.raises(PermissionError):
        bundles.export_case(bundle_case)


def test_an_export_leaves_out_a_file_deleted_after_the_listing_and_still_imports(
    bundle_case, monkeypatch
):
    meta = bundle_case.subdir("media") / ".meta"
    meta.mkdir(parents=True, exist_ok=True)
    gone = meta / "gone.json"
    gone.write_text("{}", encoding="utf-8")
    listed = bundles._case_files

    def then_deleted(case):
        files = list(listed(case))
        gone.unlink()
        return iter(files)

    monkeypatch.setattr(bundles, "_case_files", then_deleted)
    exported = bundles.export_case(bundle_case)
    with zipfile.ZipFile(exported) as archive:
        assert not [name for name in archive.namelist() if name.endswith("gone.json")]
    destination = Case.create(bundles.imported_name("Source case"))
    assert bundles.import_into(destination, exported)["case_id"]


def test_an_export_reads_the_case_manifest_under_the_case_lock(bundle_case, monkeypatch):
    """On Windows the file cannot be opened mid-rename, and every write of it holds this lock."""
    held = []
    real = Path.read_bytes

    def noting(self):
        if self == bundle_case.json_path:
            held.append(bundle_case.lock._is_owned())
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", noting)
    bundles.export_case(bundle_case)
    assert held == [True]


@pytest.mark.parametrize(
    "write",
    [
        lambda path: media_engine._write_sidecar(path, {"saved": True}),
        lambda path: sheet_engine.replace_atomic(path, b"saved"),
        lambda path: satellite._write_grid_atomic(path, {"saved": True}),
    ],
    ids=["sidecar", "sheet", "grid"],
)
def test_a_write_waits_out_an_export_reading_the_file(tmp_path, monkeypatch, write):
    """Windows refuses to rename over a file open for reading, and an export reads them all."""
    real = Path.replace
    refused = [PermissionError("in use"), PermissionError("in use")]

    def in_use(self, target):
        if refused:
            raise refused.pop()
        return real(self, target)

    monkeypatch.setattr(Path, "replace", in_use)
    target = tmp_path / "photo.png"
    target.write_bytes(b"x")
    write(target)
    assert refused == []


def test_an_export_keeps_up_with_a_case_being_written(bundle_case):
    """The real race, on whatever OS runs it: a quarter of these failed on a Windows runner."""
    folder = bundle_case.subdir("media")
    photos = [folder / f"photo-{index}.png" for index in range(12)]
    sidecar = {"pad": "x" * 20_000}
    for path in photos:
        path.write_bytes(b"x")
        media_engine._write_sidecar(path, sidecar)
    expected = {f"{bundles.BUNDLE_ROOT}/{layout.TOOL_DIR}/media/.meta/{path.name}.json" for path in photos}
    stop = threading.Event()
    writer_errors = []

    def writes():
        passes = 0
        while not stop.is_set():
            passes += 1
            try:
                media_engine._write_sidecar(photos[passes % len(photos)], sidecar)
                bundle_case.write_todos(bundle_case.read_todos())
            except OSError as exc:
                writer_errors.append(exc)

    writer = threading.Thread(target=writes, daemon=True)
    writer.start()
    try:
        for _ in range(6):
            exported = bundles.export_case(bundle_case)
            with zipfile.ZipFile(exported) as archive:
                assert expected <= set(archive.namelist())
    finally:
        stop.set()
        writer.join(timeout=20)
    assert writer_errors == []


def test_a_journal_in_a_received_bundle_never_lands_beside_the_database(bundle_case):
    """An Azimut before 0.3.1 could pack one; the bundle still imports, without it."""
    exported = bundles.export_case(bundle_case)
    db_member = f"{bundles.BUNDLE_ROOT}/{bundle_case.db_path.relative_to(bundle_case.path).as_posix()}"
    journal_member = f"{db_member}-journal"
    forged = config.bundles_dir() / "with-journal.azimut.zip"
    with zipfile.ZipFile(exported) as source:
        header = json.loads(source.read(bundles.HEADER_NAME))
        members = [
            (name, source.read(name)) for name in source.namelist()[1:-1]
        ] + [(journal_member, b"\xd9\xd5\x05\xf9\x20\xa1\x63\xd7" + b"\0" * 504)]
    header["total_size"] = sum(len(body) for _, body in members)
    records = []
    with zipfile.ZipFile(forged, "w") as archive:
        bundles._write_bytes(archive, bundles.HEADER_NAME, bundles._json_bytes(header), records)
        for name, body in members:
            bundles._write_bytes(archive, name, body, records)
        archive.writestr(
            bundles._zip_info(bundles.MANIFEST_NAME, compressed=True),
            bundles._json_bytes({"format_version": header["format_version"], "members": records}),
        )

    destination = Case.create("Journal import")
    imported = Case.open(bundles.import_into(destination, forged)["case_id"])

    assert [entity["label"] for entity in imported.list_entities()] == ["Witness"]
    assert not imported.db_path.with_name(imported.db_path.name + "-journal").exists()


def test_sealed_bundle_hides_the_zip_and_rejects_a_wrong_password(bundle_case):
    exported = bundles.export_case(bundle_case, password="correct horse")

    assert exported.name.endswith(".azimut.enc")
    assert exported.read_bytes().startswith(bundles.MAGIC)
    assert not exported.read_bytes().startswith(b"PK")
    inspected = bundles.inspect_bundle(exported, password="correct horse")
    assert inspected["sealed"] is True
    assert inspected["case_name"] == "Source case"
    assert inspected["space_ok"] is True
    assert inspected["estimated_import_bytes"] >= inspected["total_size"]
    assert inspected["free_space_bytes"] > inspected["space_reserve_bytes"]
    with pytest.raises(bundles.BundleError, match="wrong password"):
        bundles.inspect_bundle(exported, password="wrong")

    hostile = config.bundles_dir() / "hostile-kdf.azimut.enc"
    data = bytearray(exported.read_bytes())
    data[16] = 31  # log2(n), authenticated only after key derivation
    hostile.write_bytes(data)
    with pytest.raises(bundles.BundleError, match="key parameters"):
        bundles.inspect_bundle(hostile, password="correct horse")


def test_sealed_chunks_detect_truncation_before_any_case_swap(bundle_case):
    payload = os.urandom(2 * bundles.CHUNK_SIZE + 123)
    (bundle_case.subdir("media") / "large.bin").write_bytes(payload)
    exported = bundles.export_case(bundle_case, password="secret")
    truncated = config.bundles_dir() / "truncated.azimut.enc"
    truncated.write_bytes(exported.read_bytes()[:-1])
    destination = Case.create("Truncated import")

    with pytest.raises(bundles.BundleError, match="damaged|incomplete"):
        bundles.import_into(destination, truncated, password="secret")

    assert destination.path.exists()
    assert destination.list_entities() == []


def test_an_export_with_no_room_fails_once_and_says_why(bundle_case, monkeypatch):
    """It read "BundleError: not enough free space…" after three identical attempts."""
    tries = []

    def full(target, total):
        tries.append(target)
        raise bundles.BundleError("not enough free space to export this case while keeping a disk safety reserve")

    monkeypatch.setattr(bundles, "_require_export_space", full)
    job = bundles.queue_export(bundle_case)
    workqueue.drain(bundle_case)

    settled = bundle_case.get_job(job["id"])
    assert settled["state"] == "failed"
    assert settled["error"] == "not enough free space to export this case while keeping a disk safety reserve"
    assert len(tries) == 1


def _names():
    return sorted(row["name"] for row in Case.list_all())


def test_an_import_is_out_of_the_switcher_until_it_lands(bundle_case, monkeypatch):
    """The shell and the staging folder both carry a manifest. Listed, they were two
    cases named "Source case (imported)" for as long as the bundle took to unpack."""
    exported = bundles.export_case(bundle_case)
    seen = {}
    real = bundles._prepare_import_database

    def midway(*args, **kwargs):
        seen["names"] = _names()
        seen["scaffolds"] = sorted(
            path.name for path in config.cases_dir().iterdir() if layout.is_import_scaffold(path)
        )
        return real(*args, **kwargs)

    monkeypatch.setattr(bundles, "_prepare_import_database", midway)
    imported, _ = bundles.queue_import(exported)
    workqueue.drain(imported)

    assert seen["names"] == ["Source case"]
    assert seen["scaffolds"] == [imported.id, f"{imported.id}.incoming"]
    assert _names() == ["Source case", "Source case (imported)"]
    assert not layout.is_import_scaffold(imported.path)
    assert [path.name for path in config.cases_dir().iterdir() if layout.is_import_scaffold(path)] == []


def test_a_start_removes_what_an_interrupted_import_left(bundle_case):
    """Killed mid-import (the console closed on a big bundle), the empty shell and
    the half-extracted staging folder stayed, and the switcher listed both."""
    shell = bundles.create_import_case("Kyiv strike")
    staging = shell.path.with_name(f"{shell.id}.incoming")
    shutil.copytree(bundle_case.path, staging)
    layout.mark_import_scaffold(staging)
    set_aside = shell.path.with_name(f"{shell.id}.import-shell-{'0' * 32}")
    shutil.copytree(shell.path, set_aside)
    assert _names() == ["Source case"]

    assert bundles.sweep_scaffolds() == 3
    assert sorted(path.name for path in config.cases_dir().iterdir() if path.is_dir()) == [
        bundle_case.path.name
    ]
    assert Case.open(bundle_case.id).list_entities()


def test_the_sweep_leaves_an_import_under_way_alone(bundle_case):
    exported = bundles.export_case(bundle_case)
    imported, _ = bundles.queue_import(exported)

    assert bundles.sweep_scaffolds() == 0
    assert imported.path.is_dir()

    workqueue.drain(imported)
    assert Case.open(imported.id).list_entities()


def test_a_failed_import_gives_back_the_destination_its_caller_made(bundle_case, monkeypatch):
    exported = bundles.export_case(bundle_case)
    destination = Case.create("Received")

    def broken(*args, **kwargs):
        raise bundles.BundleError("the bundle does not contain a complete case")

    monkeypatch.setattr(bundles, "_prepare_import_database", broken)
    with pytest.raises(bundles.BundleError):
        bundles.import_into(destination, exported)

    assert not layout.is_import_scaffold(destination.path)
    assert "Received" in _names()


def test_importing_the_same_bundle_twice_names_the_second_destination_apart(bundle_case):
    """`Case.create` numbers a taken folder by itself now, so the distinct name
    the switcher shows has to be asked for on the name, not fallen into."""
    first = bundles.create_import_case("Source case")
    second = bundles.create_import_case("Source case")

    assert first.id != second.id
    assert first.read()["name"] == "Source case (imported)"
    assert second.read()["name"] == "Source case (imported) 2"


@pytest.mark.parametrize("password", [None, "bundle secret"])
def test_export_import_round_trip_creates_a_new_case(bundle_case, password):
    exported = bundles.export_case(bundle_case, password=password)
    destination = Case.create(bundles.imported_name("Source case"))

    result = bundles.import_into(destination, exported, password=password)
    imported = Case.open(result["case_id"])

    assert imported.id != bundle_case.id
    assert imported.read()["name"] == "Source case (imported)"
    assert [entity["label"] for entity in imported.list_entities()] == ["Witness"]
    note_path = imported.list_entities()[0]["attrs"]["path"]
    assert imported.resolve_inside(note_path).read_text(encoding="utf-8") == "# Witness\n"
    with closing(sqlite3.connect(imported.db_path)) as conn:
        meta = dict(conn.execute("SELECT key, value FROM meta"))
    assert meta["origin_case_id"] == bundle_case.id
    assert meta["imported_at"]


def test_format_one_bundle_still_imports(bundle_case):
    """The new `case/` prefix must not strand bundles written before it."""
    exported = bundles.export_case(bundle_case)
    legacy = config.bundles_dir() / "legacy-format-one.azimut.zip"
    tool_prefix = f"{bundles.BUNDLE_ROOT}/azimut/"
    with zipfile.ZipFile(exported) as source:
        header = json.loads(source.read(bundles.HEADER_NAME))
        members = [
            (name.removeprefix(tool_prefix), source.read(name))
            for name in source.namelist()
            if name.startswith(tool_prefix)
        ]
    header["format_version"] = 1
    header["total_size"] = sum(len(body) for _, body in members)
    records = []
    with zipfile.ZipFile(legacy, "w") as archive:
        bundles._write_bytes(
            archive,
            bundles.HEADER_NAME,
            bundles._json_bytes(header),
            records,
        )
        for name, body in members:
            bundles._write_bytes(archive, name, body, records)
        archive.writestr(
            bundles._zip_info(bundles.MANIFEST_NAME, compressed=True),
            bundles._json_bytes({"format_version": 1, "members": records}),
        )

    destination = Case.create("Legacy format import")
    imported = Case.open(bundles.import_into(destination, legacy)["case_id"])

    assert imported.read()["name"] == "Legacy format import"
    assert [entity["label"] for entity in imported.list_entities()] == ["Witness"]
    assert imported.read_note(imported.list_entities()[0]["id"]) == "# Witness\n"


def test_import_reapplies_the_hidden_attribute_to_the_data_directory(
    bundle_case, monkeypatch
):
    exported = bundles.export_case(bundle_case)
    destination = Case.create("Hidden database import")
    ensured = []
    real_ensure_dir = bundles.ensure_dir

    def remember(path):
        ensured.append(path)
        return real_ensure_dir(path)

    monkeypatch.setattr(bundles, "ensure_dir", remember)

    imported = Case.open(bundles.import_into(destination, exported)["case_id"])

    assert layout.data_dir(imported.path) in ensured


def test_export_import_round_trip_keeps_confirmed_relations(bundle_case):
    media = bundle_case.add_entity(
        "media",
        "GPS photo",
        {"path": "media/gps-photo.jpg"},
        by="user",
    )
    place = bundle_case.add_entity(
        "place",
        "Chosen place",
        {"lat": 48.858333, "lon": 2.350833},
        by="user",
    )
    relation = bundle_case.add_link(
        media["id"],
        place["id"],
        "located-at",
        by="user",
        status="confirmed",
    )

    exported = bundles.export_case(bundle_case)
    destination = Case.create(bundles.imported_name("Source case"))
    imported = Case.open(bundles.import_into(destination, exported)["case_id"])

    assert imported.get_link(relation["id"]) == relation
    assert imported.get_link(relation["id"])["provenance"]["status"] == "confirmed"


def test_export_import_round_trip_keeps_and_rebuilds_temporal_rows(bundle_case):
    subject = bundle_case.add_entity("person", "Witness", by="user")
    saved = bundle_case.save_temporal_claim(
        entity_id=None,
        label="The witness arrived",
        attrs={"when": "2026-08-11T10:32:14Z", "time_role": "occurred"},
        connectors={"about": [subject["id"]], "at": [], "cites": []},
        by="user",
    )

    exported = bundles.export_case(bundle_case)
    destination = Case.create(bundles.imported_name("Source case"))
    imported = Case.open(bundles.import_into(destination, exported)["case_id"])

    before = imported.timeline_page(categories=["statement"])
    assert before["items"][0]["owner_id"] == saved["entity"]["id"]
    assert imported.rebuild_temporal_projection() >= 1
    assert imported.timeline_page(categories=["statement"]) == before


def test_export_import_round_trip_keeps_the_graph_as_it_was_arranged(bundle_case):
    """A bundle is how a case reaches another machine, and an arrangement somebody
    built by hand is work. Losing it on the way would make the graph redraw itself
    from scratch on the far side, which is the one thing pinning exists to stop."""
    node = bundle_case.add_entity("person", "Dragged", by="user")
    bundle_case.pin_entities("all", {node["id"]: (-412.5, 987.25)})

    exported = bundles.export_case(bundle_case)
    destination = Case.create(bundles.imported_name("Source case"))
    imported = Case.open(bundles.import_into(destination, exported)["case_id"])

    assert imported.graph_pins("all") == {node["id"]: (-412.5, 987.25)}


def test_export_import_round_trip_keeps_saved_analysis_views(bundle_case):
    """Named readings are case state, so the raw database bundle carries them."""
    live = bundle_case.save_analysis_view({
        "id": "v_bundle",
        "name": "Source accounts",
        "mode": "live",
        "surface": "graph",
        "spec": {"version": 1, "query": {"terms": {"type": "account"}}},
        "created_at": "2026-08-10T10:00:00Z",
        "updated_at": "2026-08-10T10:00:00Z",
    })
    snapshot = bundle_case.save_analysis_view({
        "id": "v_timeline_bundle",
        "name": "Frozen chronology",
        "mode": "snapshot",
        "surface": "timeline",
        "spec": {
            "version": 1,
            "timeline": {"tracks": [{"id": "events", "categories": ["statement"]}]},
            "snapshot": {
                "captured_at": "2026-08-12T10:00:00Z",
                "entities": [],
                "links": [],
                "timeline_items": [],
                "timeline_tracks": {"events": []},
            },
        },
        "created_at": "2026-08-12T10:00:00Z",
        "updated_at": "2026-08-12T10:00:00Z",
    })

    exported = bundles.export_case(bundle_case)
    destination = Case.create(bundles.imported_name("Source case"))
    imported = Case.open(bundles.import_into(destination, exported)["case_id"])

    assert imported.get_analysis_view(live["id"]) == live
    assert imported.get_analysis_view(snapshot["id"]) == snapshot


def test_export_import_round_trip_keeps_entity_photo_galleries(bundle_case):
    subject = bundle_case.add_entity("person", "Unknown subject", by="user")
    organization = bundle_case.add_entity(
        "organization", "Unknown organization", by="user"
    )
    uploaded = media_engine.import_stream(
        bundle_case, "portrait.png", BytesIO(b"not a rendered test image")
    )
    media_id = uploaded["entity"]["id"]
    bundle_case.add_entity_images(subject["id"], [media_id])
    pixels = BytesIO()
    Image.new("RGBA", (80, 60), (30, 60, 90, 0)).save(pixels, "PNG")  # a crest, kept as WebP
    pixels.seek(0)
    direct = entity_images.import_photo(
        bundle_case, organization["id"], pixels, "logo.png"
    )["images"][0]

    exported = bundles.export_case(bundle_case)
    destination = Case.create(bundles.imported_name("Source case"))
    imported = Case.open(bundles.import_into(destination, exported)["case_id"])

    gallery = imported.entity_images(subject["id"])
    assert [(image["media_id"], image["primary"]) for image in gallery] == [
        (media_id, True)
    ]
    private_gallery = imported.entity_images(organization["id"])
    assert [(image["id"], image["direct"], image["primary"]) for image in private_gallery] == [
        (direct["id"], True, True)
    ]
    for rel in (private_gallery[0]["path"], private_gallery[0]["thumbnail"]):
        with Image.open(imported.resolve_inside(rel)) as picture:
            assert (picture.format, picture.mode) == ("WEBP", "RGBA")


def test_export_import_round_trip_keeps_the_analysts_free_zone(bundle_case):
    materials = bundle_case.path / "Source material" / "Interview"
    materials.mkdir(parents=True)
    (materials / "transcript.txt").write_text("Unedited source\n", encoding="utf-8")
    # These names belong to the ZIP container too. The `case/` member prefix
    # keeps them valid in the analyst's half of the folder.
    (bundle_case.path / bundles.HEADER_NAME).write_text("analyst file\n", encoding="utf-8")
    (bundle_case.path / bundles.MANIFEST_NAME).write_text("analyst file\n", encoding="utf-8")

    exported = bundles.export_case(bundle_case)
    with zipfile.ZipFile(exported) as archive:
        assert (
            f"{bundles.BUNDLE_ROOT}/Source material/Interview/transcript.txt"
            in archive.namelist()
        )
        assert f"{bundles.BUNDLE_ROOT}/{bundles.HEADER_NAME}" in archive.namelist()
        assert f"{bundles.BUNDLE_ROOT}/{bundles.MANIFEST_NAME}" in archive.namelist()
    destination = Case.create(bundles.imported_name("Source case"))
    imported = Case.open(bundles.import_into(destination, exported)["case_id"])

    assert (
        imported.path / "Source material" / "Interview" / "transcript.txt"
    ).read_text(encoding="utf-8") == "Unedited source\n"
    assert (imported.path / bundles.HEADER_NAME).read_text(encoding="utf-8") == "analyst file\n"
    assert (imported.path / bundles.MANIFEST_NAME).read_text(encoding="utf-8") == "analyst file\n"


def test_export_refuses_a_symbolic_link_in_the_free_zone(bundle_case, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("must not be followed\n", encoding="utf-8")
    link = bundle_case.path / "linked-source.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symbolic links are unavailable on this filesystem")

    with pytest.raises(bundles.BundleError, match="symbolic link"):
        bundles.export_case(bundle_case)


@pytest.mark.parametrize("name", ["Azimut", "AZIMUT"])
def test_free_zone_refuses_a_portable_tool_folder_collision(name):
    with pytest.raises(bundles.BundleError, match="collides"):
        bundles._check_free_name(name)


def test_manifest_is_an_allowlist_not_a_hint(bundle_case):
    exported = bundles.export_case(bundle_case)
    tampered = config.bundles_dir() / "tampered.azimut.zip"
    with zipfile.ZipFile(exported) as source, zipfile.ZipFile(tampered, "w") as target:
        for info in source.infolist()[:-1]:
            target.writestr(info, source.read(info))
        target.writestr("stowaway.txt", b"not declared")
        target.writestr(source.infolist()[-1], source.read(source.infolist()[-1]))

    destination = Case.create("Tampered import")
    with pytest.raises(bundles.BundleError, match="undeclared|do not match"):
        bundles.import_into(destination, tampered)


def _from_a_newer_azimut(exported: Path, made_by: str, **header_changes) -> Path:
    """The bundle again, as a later Azimut would write it: its version in the header
    and a folder of case state this one has never heard of."""
    later = config.bundles_dir() / f"later-{uuid.uuid4().hex[:8]}.azimut.zip"
    with zipfile.ZipFile(exported) as source, zipfile.ZipFile(later, "w") as target:
        infos = source.infolist()
        header = json.loads(source.read(infos[0]))
        target.writestr(infos[0], json.dumps({**header, "azimut_version": made_by, **header_changes}))
        for info in infos[1:-1]:
            target.writestr(info, source.read(info))
        target.writestr(
            f"{bundles.BUNDLE_ROOT}/{layout.TOOL_DIR}/.future/work.json", b"{}"
        )
        target.writestr(infos[-1], source.read(infos[-1]))
    return later


def test_a_bundle_from_a_newer_azimut_says_which_version_to_update_to(bundle_case):
    later = _from_a_newer_azimut(bundles.export_case(bundle_case), "9.1.0")

    destination = Case.create("From the future")
    with pytest.raises(bundles.BundleError, match=r"made with Azimut 9\.1\.0; update Azimut"):
        bundles.import_into(destination, later)


def test_a_newer_format_or_database_names_the_version_too(bundle_case):
    exported = bundles.export_case(bundle_case)
    for change in ({"format_version": bundles.BUNDLE_FORMAT + 1}, {"case_db_schema": bundles.SQLITE_SCHEMA + 1}):
        later = _from_a_newer_azimut(exported, "9.1.0", **change)
        with pytest.raises(bundles.BundleError, match=r"made with Azimut 9\.1\.0"):
            bundles.inspect_bundle(later)


@pytest.mark.parametrize("made_by", [bundles.__version__, "0.0.1", "<b>9.9</b>", "9" * 60, None])
def test_only_a_newer_plain_version_is_repeated_in_a_refusal(bundle_case, made_by):
    later = _from_a_newer_azimut(bundles.export_case(bundle_case), made_by)

    destination = Case.create(f"Not from the future {uuid.uuid4().hex[:6]}")
    with pytest.raises(bundles.BundleError, match="undeclared case state"):
        bundles.import_into(destination, later)


def test_export_refuses_a_folder_this_azimut_does_not_know(bundle_case):
    """What a newer Azimut wrote into the case would otherwise be left out without a word."""
    future = bundle_case.tool_root / ".future"
    future.mkdir()
    (future / "work.json").write_text("{}", encoding="utf-8")

    with pytest.raises(bundles.BundleError, match=r"'\.future' folder, likely work from a newer version"):
        bundles.export_case(bundle_case)


def test_a_stray_file_beside_the_case_state_does_not_block_an_export(bundle_case):
    (bundle_case.tool_root / ".DS_Store").write_bytes(b"\0")

    exported = bundles.export_case(bundle_case)

    with zipfile.ZipFile(exported) as archive:
        assert not any(name.endswith(".DS_Store") for name in archive.namelist())


def test_manifest_sizes_are_checked_before_extraction(bundle_case):
    exported = bundles.export_case(bundle_case)
    tampered = config.bundles_dir() / "wrong-size.azimut.zip"
    with zipfile.ZipFile(exported) as source, zipfile.ZipFile(tampered, "w") as target:
        infos = source.infolist()
        manifest = json.loads(source.read(bundles.MANIFEST_NAME))
        db_member = (
            f"{bundles.BUNDLE_ROOT}/"
            f"{bundle_case.db_path.relative_to(bundle_case.path).as_posix()}"
        )
        record = next(item for item in manifest["members"] if item["path"] == db_member)
        record["size"] += 1
        for info in infos[:-1]:
            target.writestr(info, source.read(info))
        target.writestr(infos[-1], json.dumps(manifest).encode())

    destination = Case.create("Wrong size import")
    with pytest.raises(bundles.BundleError, match="manifest member"):
        bundles.import_into(destination, tampered)

    assert destination.list_entities() == []


def test_import_refuses_a_bundle_member_marked_as_a_symbolic_link(bundle_case):
    free_file = bundle_case.path / "source.txt"
    free_file.write_text("source\n", encoding="utf-8")
    exported = bundles.export_case(bundle_case)
    tampered = config.bundles_dir() / "symlink.azimut.zip"
    member_name = f"{bundles.BUNDLE_ROOT}/source.txt"
    with zipfile.ZipFile(exported) as source, zipfile.ZipFile(tampered, "w") as target:
        for info in source.infolist():
            body = source.read(info)
            if info.filename == member_name:
                info.external_attr = 0o120777 << 16
            target.writestr(info, body)

    destination = Case.create("Symlink import")
    with pytest.raises(bundles.BundleError, match="symbolic link"):
        bundles.import_into(destination, tampered)

    assert destination.path.exists()
    assert destination.list_entities() == []


def test_bundle_header_bounds_names_and_total_sizes():
    base = {
        "format_version": bundles.BUNDLE_FORMAT,
        "case_db_schema": bundles.SQLITE_SCHEMA,
        "case_name": "Case",
        "origin_case_id": "case",
        "total_size": 0,
    }
    with pytest.raises(bundles.BundleError, match="case name"):
        bundles._validate_header({**base, "case_name": "x" * (bundles.MAX_CASE_NAME + 1)})
    with pytest.raises(bundles.BundleError, match="total size"):
        bundles._validate_header({**base, "total_size": -1})
    with pytest.raises(bundles.BundleError, match="total size"):
        bundles._validate_header({**base, "total_size": bundles.MAX_DECLARED_SIZE + 1})


@pytest.mark.parametrize(
    "names",
    [
        ["case.json", "media/../case.db"],
        ["case.json", "media/./photo.jpg"],
        ["case.json", "media/photo.jpg", "media//photo.jpg"],
        ["case.json", "media/CON.txt"],
        ["case.json", "media/photo:stream"],
        ["case.json", "media/photo. "],
    ],
)
def test_bundle_member_names_are_safe_on_every_supported_os(names):
    with pytest.raises(bundles.BundleError, match="not portable"):
        bundles._validate_member_names(names)


def test_bundle_members_cannot_alias_on_case_insensitive_filesystems():
    # named, so the analyst knows which of the two to rename
    with pytest.raises(bundles.BundleError, match="'media/Photo.jpg' and 'media/photo.jpg' are one file"):
        bundles._validate_member_names(["media/Photo.jpg", "media/photo.jpg"])


def test_import_space_is_dynamic_instead_of_a_small_fixed_bundle_cap(
    bundle_case, monkeypatch
):
    exported = bundles.export_case(bundle_case)
    total = 40 * 1024 * 1024 * 1024
    free = 30 * 1024 * 1024 * 1024
    monkeypatch.setattr(
        bundles.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(total=total, used=total - free, free=free),
    )

    preview = bundles.inspect_bundle(exported)
    assert preview["large_bundle"] is False
    assert preview["space_ok"] is True

    free = preview["total_size"] + preview["space_reserve_bytes"] - 1
    monkeypatch.setattr(
        bundles.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(total=total, used=total - free, free=free),
    )
    preview = bundles.inspect_bundle(exported)
    assert preview["space_ok"] is False
    with pytest.raises(bundles.BundleError, match="not enough free space"):
        bundles.queue_import(exported)


def test_staged_upload_stops_before_consuming_the_disk_reserve(
    tmp_workspace, monkeypatch
):
    total = 10 * 1024 * 1024 * 1024
    reserve = bundles.disk_reserve(total)
    monkeypatch.setattr(
        bundles.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(total=total, used=total - reserve - 3, free=reserve + 3),
    )

    with pytest.raises(bundles.BundleError, match="not enough free space"):
        bundles.stage_upload(BytesIO(b"four"))

    imports = config.bundles_dir() / ".imports"
    assert list(imports.glob("*")) == []


def test_export_stops_before_consuming_the_disk_reserve(bundle_case, monkeypatch):
    total = 10 * 1024 * 1024 * 1024
    reserve = bundles.disk_reserve(total)
    monkeypatch.setattr(
        bundles.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(total=total, used=total - reserve, free=reserve),
    )

    with pytest.raises(bundles.BundleError, match="not enough free space"):
        bundles.export_case(bundle_case)

    assert not any(config.bundles_dir().glob("*.tmp"))


def test_every_top_level_case_entry_has_a_bundle_decision(bundle_case):
    """The drift gate: a new directory in the case ships in the bundle or is
    listed as deliberately left behind, never silently dropped.

    It reads the tool root, because that is what a bundle carries and how it
    names its members. What sits beside it in the case folder is the analyst's
    and answers to its own rule.
    """
    assert all(
        bundles.classify_case_entry(path.name) is not None
        for path in bundle_case.tool_root.iterdir()
    )


def test_export_cannot_escape_the_workspace_bundle_directory(bundle_case, tmp_path):
    with pytest.raises(bundles.BundleError, match="must stay"):
        bundles.export_case(bundle_case, output=tmp_path / "outside.azimut.zip")


def test_passwords_never_enter_durable_job_payloads(bundle_case):
    export_job = bundles.queue_export(bundle_case, password="export secret")
    source = bundles.export_case(bundle_case, password="import secret")
    imported, import_job = bundles.queue_import(source, password="import secret")

    assert export_job["payload"]["sealed"] is True
    assert "password" not in export_job["payload"]
    assert import_job["payload"]["sealed"] is True
    assert "password" not in import_job["payload"]
    with closing(sqlite3.connect(bundle_case.db_path)) as conn:
        export_payload = conn.execute(
            "SELECT payload_json FROM jobs WHERE id = ?", (export_job["id"],)
        ).fetchone()[0]
    with closing(sqlite3.connect(imported.db_path)) as conn:
        import_payload = conn.execute(
            "SELECT payload_json FROM jobs WHERE id = ?", (import_job["id"],)
        ).fetchone()[0]
    assert "export secret" not in export_payload
    assert "import secret" not in import_payload


def test_durable_export_and_import_jobs_finish_on_the_case_queue(bundle_case):
    export_job = bundles.queue_export(bundle_case)
    assert workqueue.drain(bundle_case) >= 1
    exported = Path(export_job["payload"]["output"])
    assert exported.is_file()
    assert bundle_case.get_job(export_job["id"])["state"] == "ready"

    imported, import_job = bundles.queue_import(exported)
    assert workqueue.drain(imported) == 1
    restored = Case.open(imported.id)
    assert restored.get_job(import_job["id"])["state"] == "ready"
    assert [entity["label"] for entity in restored.list_entities()] == ["Witness"]


def test_a_failed_import_removes_its_empty_case_shell(bundle_case):
    exported = bundles.export_case(bundle_case)
    tampered = config.bundles_dir() / "broken.azimut.zip"
    data = bytearray(exported.read_bytes())
    data[len(data) // 2] ^= 0xFF
    tampered.write_bytes(data)

    imported, job = bundles.queue_import(tampered)
    case_id = imported.id
    workqueue.drain(imported)

    assert not imported.path.exists()
    status = bundles.job_status(case_id, job["id"])
    assert status["state"] == "failed"


def test_an_import_says_it_runs_while_its_folder_is_swapped(bundle_case, monkeypatch):
    """Between the shell set aside and the imported case moved in, there is no folder to open:
    the browser asking then heard a 404 (a failed import to it) or a database moved under it."""
    exported = bundles.export_case(bundle_case)
    imported, job = bundles.queue_import(exported)
    seen = []
    unmark = layout.unmark_import_scaffold

    def asked_mid_swap(path):
        if path != imported.path:
            seen.append((imported.path.exists(), bundles.job_status(imported.id, job["id"])))
        return unmark(path)

    monkeypatch.setattr(layout, "unmark_import_scaffold", asked_mid_swap)
    assert bundles.job_status(imported.id, job["id"])["state"] == "queued"
    assert workqueue.drain(imported) == 1

    [(folder_there, status)] = seen
    assert not folder_there
    assert status["id"] == job["id"] and status["kind"] == bundles.IMPORT_JOB and status["state"] == "running"
    assert bundles.job_status(imported.id, job["id"])["state"] == "ready"
    assert bundles.job_status(imported.id, "not-this-one") is None


def test_browser_upload_previews_then_imports_and_removes_staging(client, bundle_case):
    exported = bundles.export_case(bundle_case, password="secret")
    response = client.post(
        "/api/cases/bundles/inspect",
        files={"file": ("source.azimut.enc", BytesIO(exported.read_bytes()), "application/octet-stream")},
        data={"password": "secret"},
    )

    assert response.status_code == 200
    preview = response.json()
    assert preview["case_name"] == "Source case"
    assert "path" not in preview
    assert preview["space_ok"] is True
    assert preview["estimated_import_bytes"] >= preview["total_size"]
    staged = bundles.uploaded_bundle(preview["upload_id"])

    started = client.post(
        "/api/cases/bundles/import",
        json={"upload_id": preview["upload_id"], "password": "secret"},
    )
    assert started.status_code == 200
    body = started.json()
    imported = Case.open(body["case_id"])
    assert workqueue.drain(imported) == 1
    assert not staged.exists()
    assert Case.open(body["case_id"]).read()["name"] == "Source case (imported)"


def test_browser_upload_can_be_discarded_and_invalid_content_is_removed(client, bundle_case):
    exported = bundles.export_case(bundle_case)
    preview = client.post(
        "/api/cases/bundles/inspect",
        files={"file": ("source.azimut.zip", exported.read_bytes(), "application/zip")},
    ).json()
    staged = bundles.uploaded_bundle(preview["upload_id"])

    discarded = client.delete(f"/api/cases/bundles/uploads/{preview['upload_id']}")
    assert discarded.status_code == 200
    assert not staged.exists()

    invalid = client.post(
        "/api/cases/bundles/inspect",
        files={"file": ("fake.zip", b"not a bundle", "application/zip")},
    )
    assert invalid.status_code == 400
    assert list((config.bundles_dir() / ".imports").glob("*.bundle")) == []


def test_ready_export_downloads_as_an_attachment(client, bundle_case):
    started = client.post(
        f"/api/cases/{bundle_case.id}/bundle/export",
        json={"password": None},
    )
    assert started.status_code == 200
    job_id = started.json()["job_id"]
    assert "output" not in started.json()
    assert workqueue.drain(bundle_case) >= 1

    status = client.get(f"/api/cases/{bundle_case.id}/bundle/jobs/{job_id}")
    assert "payload" not in status.json()
    response = client.get(
        f"/api/cases/{bundle_case.id}/bundle/jobs/{job_id}/download"
    )
    assert response.status_code == 200
    assert response.content.startswith(b"PK")
    assert "attachment;" in response.headers["content-disposition"]
    assert ".azimut.zip" in response.headers["content-disposition"]


def test_abandoned_browser_uploads_expire(bundle_case):
    upload_id, staged = bundles.stage_upload(BytesIO(b"old upload"))
    os.utime(staged, (0, 0))

    bundles.cleanup_uploads(now=bundles.UPLOAD_MAX_AGE + 1)

    assert not staged.exists()
    with pytest.raises(bundles.BundleError, match="not found"):
        bundles.uploaded_bundle(upload_id)
