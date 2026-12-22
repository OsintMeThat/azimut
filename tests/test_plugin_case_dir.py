"""A plugin's own folder in a case (`PluginHost.case_dir`): inside the case, made on the first ask, gone with
the case, never in a bundle."""

from __future__ import annotations

import sys

import pytest

from azimut import layout, plugins
from azimut.engine import artifacts, bundles
from azimut.workspace import Case


def _case(client, name="Scout's case"):
    return client.post("/api/cases", json={"name": name}).json()["id"]


def test_the_folder_is_made_in_the_case_on_the_first_ask(client):
    case_id = _case(client)
    case = Case.open(case_id)
    assert not (case.tool_root / layout.PLUGINS_DIR).exists()  # never at a case's birth
    host = plugins.PluginHost("scout")
    folder = host.case_dir(case_id)
    # answered in full: a temp folder on Windows may be written short, as RUNNER~1
    assert folder == (case.tool_root / layout.PLUGINS_DIR / "scout").resolve() and folder.is_dir()
    (folder / "run.py").write_text("print('hi')\n", encoding="utf-8")
    assert host.case_dir(case_id) == folder and (folder / "run.py").is_file()
    other = plugins.PluginHost("other").case_dir(case_id)
    assert other.parent == folder.parent and other != folder


@pytest.mark.parametrize("case_id", ["nope", "../elsewhere", "a/b", "..", ""])
def test_a_case_that_is_not_there_is_refused(client, case_id):
    with pytest.raises(ValueError):
        plugins.PluginHost("scout").case_dir(case_id)


def test_it_goes_with_the_case_when_the_case_is_deleted(client):
    case_id = _case(client)
    folder = plugins.PluginHost("scout").case_dir(case_id)
    (folder / "memory.md").write_text("x", encoding="utf-8")
    assert client.delete(f"/api/cases/{case_id}").status_code == 200
    assert not folder.exists()


def test_deleting_the_case_s_entities_and_emptying_its_trash_leaves_it(client):
    case_id = _case(client)
    folder = plugins.PluginHost("scout").case_dir(case_id)
    (folder / "memory.md").write_text("x", encoding="utf-8")
    place = client.post(f"/api/cases/{case_id}/entities", json={"type": "place", "label": "Ridge", "attrs": {}}).json()
    client.delete(f"/api/cases/{case_id}/entities/{place['id']}")
    client.delete(f"/api/cases/{case_id}/trash")
    assert (folder / "memory.md").is_file()
    assert layout.PLUGINS_DIR in artifacts.UNOWNED


def test_a_promoted_scratch_case_keeps_it(client):
    scratch = client.post("/api/cases/scratch").json()["id"]
    (plugins.PluginHost("scout").case_dir(scratch) / "memory.md").write_text("x", encoding="utf-8")
    promoted = client.post(f"/api/cases/{scratch}/promote", json={"name": "Kept"}).json()["id"]
    assert (plugins.PluginHost("scout").case_dir(promoted) / "memory.md").read_text(encoding="utf-8") == "x"


def test_no_bundle_carries_it(client):
    case_id = _case(client)
    (plugins.PluginHost("scout").case_dir(case_id) / "run.py").write_text("print('hi')\n", encoding="utf-8")
    case = Case.open(case_id)
    assert bundles.classify_case_entry(layout.PLUGINS_DIR) == "not-bundled"
    assert bundles.classify_case_entry(f"{layout.PLUGINS_DIR}/scout/run.py") == "not-bundled"
    exported = bundles.export_case(case)
    destination = Case.create(bundles.imported_name(case.id))
    landed = Case.open(bundles.import_into(destination, exported)["case_id"])
    assert not (landed.tool_root / layout.PLUGINS_DIR).exists()


def test_the_folder_is_a_hidden_one_of_the_case(client):
    case_id = _case(client)
    case = Case.open(case_id)
    plugins.PluginHost("scout").case_dir(case_id)
    assert layout.plugins_dir(case.path) in layout.hidden_dirs(case.path)


@pytest.mark.skipif(sys.platform == "win32", reason="a symbolic link needs a privilege on Windows")
def test_a_link_pointing_out_of_the_case_is_refused(client, tmp_path):
    case_id = _case(client)
    case = Case.open(case_id)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (case.tool_root / layout.PLUGINS_DIR).mkdir()
    (case.tool_root / layout.PLUGINS_DIR / "scout").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="no folder for this plugin"):
        plugins.PluginHost("scout").case_dir(case_id)
    (case.tool_root / layout.PLUGINS_DIR / "scout").unlink()
    (case.tool_root / layout.PLUGINS_DIR).rmdir()
    (case.tool_root / layout.PLUGINS_DIR).symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        plugins.PluginHost("scout").case_dir(case_id)
    assert list(outside.iterdir()) == []


def test_a_scratch_case_holding_a_plugin_s_work_is_never_reaped(client):
    scratch = client.post("/api/cases/scratch").json()["id"]
    path = Case.open(scratch).path
    assert not Case._holds_content(path)
    (plugins.PluginHost("scout").case_dir(scratch) / "memory.md").write_text("x", encoding="utf-8")
    assert Case._holds_content(path)
