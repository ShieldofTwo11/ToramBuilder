import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.game_data import (
    export_game_data, import_game_data, layout_source_from_game_data,
    skills_source_from_game_data, validate_game_data, write_release_data,
)
from core.storage import Storage

PROJECT = Path(__file__).resolve().parents[1]


def make_store(path):
    store = Storage(path)
    store.import_skill_source(PROJECT / "data" / "skills_source.json")
    store.import_layouts(PROJECT / "data" / "skill_layouts.json")
    return store


def test_game_data_export_and_update_preserve_builds(tmp_path):
    origin = make_store(tmp_path / "origin.sqlite3")
    destination = make_store(tmp_path / "destination.sqlite3")
    original = origin.search_skills(query="Assassin Stab")[0]
    target = destination.get_skill(original["id"])

    # Simulate owner maintenance in the desktop app, including a captured-skill rename.
    origin.update_skill(original["id"], name="Assassin Stab Updated", mp_cost=777,
                        description="Updated by the catalogue maintainer.")
    origin.set_node_position("Assassin_Skill", "Assassin Stab Updated", 2.5, 4)
    origin.add_skill("Assassin_Skill", "Assassin", "Future Game Skill", mp_cost=100,
                     description="Added after a game update", col=8, row=8)
    build_id = destination.save_build({
        "name": "Do not lose me", "available_skill_points": 100, "available_stat_points": 50,
        "skill_levels": {str(target["id"]): 7}, "stat_allocations": {"STR": 10}, "notes": "safe",
    })
    local_id = destination.add_skill("Custom_Skill", "Custom", "Keep Local Custom Skill", col=0, row=0)

    snapshot = export_game_data(origin, "2026.11.30-test")
    validate_game_data(snapshot)
    assert snapshot["format"] == "toram-game-data" and snapshot["version"] == 1
    assert len(snapshot["trees"]) == 27
    assassin = next(t for t in snapshot["trees"] if t["key"] == "Assassin_Skill")
    assert any(s["name"] == "Future Game Skill" for s in assassin["skills"])

    result = import_game_data(destination, snapshot)
    assert result["added"] == 1 and result["updated"] >= 1
    preserved = destination.get_skill(target["id"])
    assert preserved["name"] == "Assassin Stab Updated"
    assert preserved["mp_cost"] == 777
    assert preserved["description"] == "Updated by the catalogue maintainer."
    assert destination.get_build(build_id)["skill_levels"] == {str(target["id"]): 7}
    assert destination.get_build(build_id)["notes"] == "safe"
    assert destination.get_skill(local_id) is not None, "partial updates never delete local skills"
    assert destination.search_skills(query="Future Game Skill")
    nodes = destination.load_layouts()["Assassin_Skill"]["nodes"]
    assert next(n for n in nodes if n["name"] == "Assassin Stab Updated")["col"] == 2.5
    assert destination.get_meta("game_data_version") == "2026.11.30-test"

    # A second application is a no-op for catalogue fields and keeps the same IDs.
    again = import_game_data(destination, snapshot)
    assert again["added"] == 0 and again["updated"] == 0
    origin.close(); destination.close()


def test_release_export_writes_all_generated_inputs(tmp_path):
    store = make_store(tmp_path / "release.sqlite3")
    paths = write_release_data(store, tmp_path / "out", "release-test")
    assert set(paths) == {"game_data", "skills_source", "skill_layouts", "release_info"}
    for path in paths.values():
        assert path.exists()
    game = json.loads(paths["game_data"].read_text(encoding="utf-8"))
    source = json.loads(paths["skills_source"].read_text(encoding="utf-8"))
    layouts = json.loads(paths["skill_layouts"].read_text(encoding="utf-8"))
    assert len(game["trees"]) == len(source) == len(layouts) == 27
    assert sum(len(t["skills"]) for t in game["trees"]) == 412
    assert skills_source_from_game_data(game) == source
    assert layout_source_from_game_data(game) == layouts
    store.close()


def test_game_data_rejects_invalid_files(tmp_path):
    store = make_store(tmp_path / "invalid.sqlite3")
    with pytest.raises(ValueError, match="Not a Toram"):
        validate_game_data({})
    with pytest.raises(ValueError, match="data_version"):
        validate_game_data({"format": "toram-game-data", "version": 1, "trees": []})
    with pytest.raises(ValueError, match="version"):
        export_game_data(store, " ")
    store.close()
