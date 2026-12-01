import json
from pathlib import Path
import re
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.storage import Storage
from core.tree_layout import layouts_from_dict


def test_catalogue_import_and_build_roundtrip(tmp_path):
    project = Path(__file__).resolve().parents[1]
    store = Storage(tmp_path / "test.sqlite3")
    count = store.import_skill_source(project / "data" / "skills_source.json")
    assert count == 412
    assert len(store.list_trees()) == 27
    matches = store.search_skills(query="Assassin Stab")
    assert matches and matches[0]["name"] == "Assassin Stab"

    build_id = store.save_build({
        "name": "Test build", "character_name": "", "status": "In Progress",
        "available_skill_points": 418, "available_stat_points": 250,
        "skill_levels": {str(matches[0]["id"]): 5},
        "stat_allocations": {"STR": 100}, "notes": "unfinished is okay"
    })
    loaded = store.get_build(build_id)
    assert loaded["skill_levels"][str(matches[0]["id"])] == 5
    assert loaded["stat_allocations"]["STR"] == 100
    assert loaded["notes"] == "unfinished is okay"
    store.close()


def test_layout_import_fingerprint_and_editing(tmp_path):
    project = Path(__file__).resolve().parents[1]
    store = Storage(tmp_path / "test.sqlite3")
    store.import_skill_source(project / "data" / "skills_source.json")
    assert store.import_layouts(project / "data" / "skill_layouts.json") is True
    # second import with the same file is a no-op
    assert store.import_layouts(project / "data" / "skill_layouts.json") is False

    raw = store.load_layouts()
    layouts = layouts_from_dict(raw)
    assert set(layouts) == {t.replace("_", " ").removesuffix(" Skill") for t in raw}
    phalanx = layouts["Phalanx"]
    halves = [c for c, _ in phalanx.nodes.values() if float(c) != int(c)]
    assert halves, "Phalanx half-column positions were lost"
    assert all(l.parent in phalanx.nodes and l.child in phalanx.nodes for l in phalanx.links)

    # editing: move a node, add/remove a link, and cascade a rename
    store.set_node_position("Phalanx_Skill", "Rampart", 2.5, 6)
    assert layouts_from_dict(store.load_layouts())["Phalanx"].nodes["Rampart"] == (2.5, 6)
    store.upsert_link("Phalanx_Skill", "Dragon Leap", "Rampart", status="confirmed", required_level=5)
    links = store.incoming_links("Phalanx_Skill", "Rampart")
    assert any(l["parent_name"] == "Dragon Leap" and l["required_level"] == 5 for l in links)
    store.remove_link("Phalanx_Skill", "Dragon Leap", "Rampart")
    assert not any(l["parent_name"] == "Dragon Leap" for l in store.incoming_links("Phalanx_Skill", "Rampart"))
    store.rename_node("Phalanx_Skill", "Rampart", "Bulwark")
    raw2 = store.load_layouts()
    names = {n["name"] for n in raw2["Phalanx_Skill"]["nodes"]}
    assert "Bulwark" in names and "Rampart" not in names
    store.close()


def test_skill_crud(tmp_path):
    project = Path(__file__).resolve().parents[1]
    store = Storage(tmp_path / "test.sqlite3")
    store.import_skill_source(project / "data" / "skills_source.json")
    store.import_layouts(project / "data" / "skill_layouts.json")

    # add
    skill_id = store.add_skill("Guard_Skill", "Guard", "Test Slash", mp_cost=120,
                               passive=False, weapon_text="Greatsword",
                               description="A test skill.", col=1, row=2)
    row = store.get_skill(skill_id)
    assert row["name"] == "Test Slash" and row["mp_cost"] == 120 and row["passive"] == 0
    assert json.loads(row["weapons_json"]) == ["Greatsword"]
    pos = {n["name"]: (n["col"], n["row"]) for n in store.load_layouts()["Guard_Skill"]["nodes"]}
    assert pos["Test Slash"] == (1, 2)

    # prerequisite link + invested level in a build
    guard = store.search_skills(tree="Guard", query="Heavy Armor Mastery")[0]
    store.upsert_link("Guard_Skill", "Heavy Armor Mastery", "Test Slash", required_level=5)
    build_id = store.save_build({"name": "B", "skill_levels": {str(skill_id): 3}, "stat_allocations": {}})
    assert store.get_build(build_id)["skill_levels"][str(skill_id)] == 3

    # update (rename cascades into the layout tables)
    store.update_skill(skill_id, name="Renamed Slash", mp_cost=150, move_node=True, col=3, row=4)
    raw = store.load_layouts()
    names = {n["name"] for n in raw["Guard_Skill"]["nodes"]}
    assert "Renamed Slash" in names and "Test Slash" not in names
    pos = {n["name"]: (n["col"], n["row"]) for n in raw["Guard_Skill"]["nodes"]}
    assert pos["Renamed Slash"] == (3, 4)
    assert store.incoming_links("Guard_Skill", "Renamed Slash")[0]["parent_name"] == "Heavy Armor Mastery"

    # delete removes the row, its links, its node and the level in builds
    store.delete_skill(skill_id)
    assert store.get_skill(skill_id) is None
    raw = store.load_layouts()
    names = {n["name"] for n in raw["Guard_Skill"]["nodes"]}
    assert "Renamed Slash" not in names
    assert store.incoming_links("Guard_Skill", "Renamed Slash") == []
    assert str(skill_id) not in store.get_build(build_id)["skill_levels"]
    store.close()


def test_build_share_id_and_export_import_roundtrip(tmp_path):
    """A build can be opened by its stable ID and transferred with stats and levels intact."""
    from core.sharing import decode_share_code, encode_share_code
    from core.storage import normalize_share_id

    project = Path(__file__).resolve().parents[1]
    origin = Storage(tmp_path / "origin.sqlite3")
    destination = Storage(tmp_path / "destination.sqlite3")
    for store in (origin, destination):
        store.import_skill_source(project / "data" / "skills_source.json")

    skill = origin.search_skills(query="Assassin Stab")[0]
    build_id = origin.save_build({
        "name": "Shared mage", "character_name": "Test character", "status": "Experimental",
        "available_skill_points": 120, "available_stat_points": 100,
        "skill_levels": {str(skill["id"]): 7},
        "stat_allocations": {"STR": 0, "INT": 80, "VIT": 0, "AGI": 0, "DEX": 20, "CRT": 0},
        "notes": "Portable build notes",
    })
    original = origin.get_build(build_id)
    share_id = original["share_id"]
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{5}-[0-9A-HJKMNP-TV-Z]{5}", share_id)
    assert origin.get_build_by_share_id(share_id.replace("-", "").lower())["id"] == build_id
    assert normalize_share_id(share_id.replace("-", "").lower()) == share_id

    # Saving an existing build never changes its public ID.
    original["notes"] = "Updated before export"
    origin.save_build(original)
    assert origin.get_build(build_id)["share_id"] == share_id

    payload = origin.export_build(build_id)
    assert payload["format"] == "toram-build-share" and payload["share_id"] == share_id
    # Force the portable fallback: match by tree + stable skill name when catalogue IDs differ.
    destination.set_meta("skills_fingerprint", "different-catalogue")
    result = destination.import_build(decode_share_code(encode_share_code(payload)))
    assert result["replaced"] is False and result["missing_skills"] == []
    assert result["matched_by_fingerprint"] is False
    imported = destination.get_build(result["build_id"])
    assert imported["share_id"] == share_id
    assert imported["name"] == "Shared mage"
    assert imported["skill_levels"] == {str(skill["id"]): 7}
    assert imported["stat_allocations"]["INT"] == 80
    assert imported["stat_allocations"]["DEX"] == 20
    assert imported["available_stat_points"] == 100
    assert imported["notes"] == "Updated before export"

    # Re-importing the same shared snapshot updates it instead of creating duplicates.
    again = destination.import_build(payload)
    assert again["replaced"] is True and again["build_id"] == imported["id"]
    assert len(destination.list_builds()) == 1

    # Unknown skills are explicitly reported rather than silently dropped.
    payload["skills"].append({"id": 999999, "tree_key": "Custom_Skill",
                              "name": "Skill not in this catalogue", "level": 10})
    with_missing = destination.import_build(payload)
    assert with_missing["missing_skills"] == ["Skill not in this catalogue"]
    assert destination.get_build(imported["id"])["skill_levels"] == {str(skill["id"]): 7}

    with pytest.raises(ValueError, match="version"):
        destination.import_build({**payload, "version": 999})
    origin.close()
    destination.close()


def test_database_backup_is_consistent(tmp_path):
    store = Storage(tmp_path / "live.sqlite3")
    build_id = store.save_build({"name": "Before update", "skill_levels": {}, "stat_allocations": {}})
    backup_path = store.backup_to(tmp_path / "backups" / "before_update.sqlite3")
    store.delete_build(build_id)
    backup = Storage(backup_path)
    assert backup.get_build(build_id)["name"] == "Before update"
    assert store.get_build(build_id) is None
    backup.close(); store.close()


def test_existing_builds_receive_stable_share_ids_on_migration(tmp_path):
    """Databases created before the share_id column are upgraded without losing builds."""
    db_path = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE builds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            character_name TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'In Progress',
            available_skill_points INTEGER NOT NULL DEFAULT 0,
            available_stat_points INTEGER NOT NULL DEFAULT 0,
            skill_levels_json TEXT NOT NULL DEFAULT '{}',
            stat_allocations_json TEXT NOT NULL DEFAULT '{}',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO builds(name,notes) VALUES('Legacy one','keep me');
        INSERT INTO builds(name,notes) VALUES('Legacy two','keep me too');
    """)
    conn.commit(); conn.close()

    store = Storage(db_path)
    builds = store.list_builds()
    assert len(builds) == 2
    ids = [b["share_id"] for b in builds]
    assert all(ids) and len(set(ids)) == 2
    assert store.get_build(builds[0]["id"])["notes"] in ("keep me", "keep me too")
    for build in builds:
        assert store.get_build_by_share_id(build["share_id"])["id"] == build["id"]
    store.close()

    # Reopening runs the migration again but does not regenerate IDs.
    reopened = Storage(db_path)
    assert [b["share_id"] for b in reopened.list_builds()] == ids
    reopened.close()
