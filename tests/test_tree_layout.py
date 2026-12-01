import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
from core.tree_layout import load_layouts, prerequisite_warnings, skill_state, link_satisfied, DEFAULT_PREREQ_LEVEL

DATA = Path(__file__).resolve().parents[1] / "data"
LAYOUTS = load_layouts(DATA / "skill_layouts.json")
SOURCE = json.loads((DATA / "skills_source.json").read_text(encoding="utf-8"))


def test_every_tree_has_a_layout():
    trees = {k.replace("_", " ").removesuffix(" Skill") for k in SOURCE}
    assert trees == set(LAYOUTS)


def test_layout_skills_exist_in_catalogue():
    for key, tree in SOURCE.items():
        names = {s["name"] for s in tree["skills"]}
        lay = LAYOUTS[key.replace("_", " ").removesuffix(" Skill")]
        assert set(lay.nodes) <= names, key
        assert set(lay.unplaced) <= names, key
        assert set(lay.nodes) | set(lay.unplaced) == names, key


def test_no_two_skills_share_a_grid_cell():
    for lay in LAYOUTS.values():
        assert len(set(lay.nodes.values())) == len(lay.nodes), lay.name


def test_links_reference_placed_skills_and_have_status():
    for lay in LAYOUTS.values():
        for l in lay.links:
            assert l.parent in lay.nodes and l.child in lay.nodes
            assert l.status in ("confirmed", "unverified")
            assert len(lay.polyline(l)) >= 2


def test_battle_chain_is_confirmed():
    lay = LAYOUTS["Battle"]
    pairs = {(l.parent, l.child): l for l in lay.links}
    assert pairs[("Magic UP", "Concentrate")].status == "confirmed"
    assert pairs[("Magic UP", "Concentrate")].needed == 5


def test_prerequisite_warning_does_not_block_and_clears():
    lay = LAYOUTS["Battle"]
    assert prerequisite_warnings(lay, {"Concentrate": 3})            # parent Magic UP is 0 -> warn
    assert not prerequisite_warnings(lay, {"Concentrate": 3, "Magic UP": 5})
    assert not prerequisite_warnings(lay, {})


def test_state_and_default_level():
    lay = LAYOUTS["Battle"]
    assert skill_state(lay, "Magic UP", {}) == "root"
    assert skill_state(lay, "Concentrate", {}) == "locked"
    assert skill_state(lay, "Concentrate", {"Magic UP": 4}) == "locked"
    assert skill_state(lay, "Concentrate", {"Magic UP": 5}) == "unlocked"
    assert DEFAULT_PREREQ_LEVEL == 5
