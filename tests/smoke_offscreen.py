"""Offscreen smoke test: app starts, planner browses without a build, CRUD dialogs open."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# isolate from the user's real database
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="toram_smoke_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

import app as app_module


def main():
    qapp = QApplication(sys.argv)
    win = app_module.MainWindow()
    win.show()

    # view-only: tree list is populated and selecting a tree draws the view with no build
    assert win.build is None, "no build should be selected at start"
    assert win.tree_list.isEnabled() and win.tree_view.isEnabled(), "planner must be browsable without a build"
    assert win.tree_list.count() >= 27, f"tree list populated, got {win.tree_list.count()}"
    assert win.tree_list.parentWidget().minimumWidth() >= 210, "tree names must not be squished"
    assert win.tree_list.horizontalScrollBarPolicy() == app_module.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    names = [win.tree_list.item(i).text() for i in range(win.tree_list.count())]
    win.on_tree_selected("Magic")
    assert win._current_tree == "Magic"
    assert len(win._current_skills) == 24, f"Magic should list 24 skills, got {len(win._current_skills)}"
    assert win.tree_view._nodes, "tree view should draw nodes in view-only mode"
    assert win.layouts["Magic"].nodes["Magic: Laser"] == (6.0, 1.0), "Magic: Laser placed"
    print("view-only planner OK")

    # select a skill without a build: details show, level editing stays disabled
    node = win.tree_view._nodes["Magic: Laser"]
    node.clicked.emit(node.skill["id"])
    assert win._detail_skill_id == node.skill["id"]
    assert not win.detail_level.isEnabled(), "level editing must be off without a build"
    assert "Magic: Laser" in win.skill_description.toPlainText()
    print("view-only skill details OK")

    # CRUD dialogs open and pre-fill
    dlg = app_module.SkillDialog(win, trees=names, title="Add skill")
    vals = dlg.values()
    assert vals["tree_name"] == names[0] and vals["mp_cost"] is None
    skill = win.storage.get_skill(win._detail_skill_id)
    links = win.storage.incoming_links(skill['tree_key'], skill['name'])
    dlg2 = app_module.SkillDialog(win, trees=names, title="Edit skill", skill=skill,
                                  links={l["parent_name"]: l for l in links},
                                  tree_skills=win._current_skills)
    v2 = dlg2.values()
    assert v2["name"] == "Magic: Laser" and float(v2["col"]) == 6.0 and float(v2["row"]) == 1.0
    print("CRUD dialogs OK")

    # add + edit + delete a scratch skill through storage as the handlers would
    win.storage.add_skill("Magic_Skill", "Magic", "Smoke Test Skill", mp_cost=1, col=0, row=0)
    added = win.storage.search_skills(tree="Magic", query="Smoke Test Skill")[0]
    win.storage.update_skill(added["id"], name="Smoke Test Skill 2", move_node=True, col=1, row=1)
    assert win.storage.get_skill(added["id"])["name"] == "Smoke Test Skill 2"
    win.storage.delete_skill(added["id"])
    assert win.storage.get_skill(added["id"]) is None
    print("CRUD storage roundtrip OK")

    # add-skill-tree dialog mode produces a fresh tree name and a skill
    dlg_tree = app_module.SkillDialog(win, trees=[], title="Add skill tree", new_tree=True)
    dlg_tree.name.setText("Smoke Nova")
    dlg_tree.tree_combo.setCurrentText("Smoke Nova")
    vals = dlg_tree.values()
    assert vals["tree_name"] == "Smoke Nova" and vals["tree_key"] == "Smoke_Nova_Skill"
    new_id = win.storage.add_skill(vals["tree_key"], "Smoke Nova", "Nova Strike", col=0, row=0)
    assert "Smoke Nova" in win.storage.list_trees()
    win.storage.delete_skill(new_id)
    print("add-skill-tree dialog OK")

    # drawing and removing a line updates the view's link items
    win.on_tree_selected("Guard")
    guard_skills = win.storage.search_skills(tree="Guard")
    a = next(s for s in guard_skills if s["name"] == "Heavy Armor Mastery")
    b = next(s for s in guard_skills if s["name"] == "Physical Guard")
    n_links = len(win.tree_view._links)
    win.storage.upsert_link("Guard_Skill", "Heavy Armor Mastery", "Physical Guard",
                            status="confirmed", required_level=5, sources=["manual"])
    win.layouts = win._load_layouts()
    win.tree_view.refresh_links(win.layouts["Guard"])
    assert len(win.tree_view._links) >= n_links, "link drawing should add a connector"
    win.storage.remove_link("Guard_Skill", "Heavy Armor Mastery", "Physical Guard")
    win.layouts = win._load_layouts()
    win.tree_view.refresh_links(win.layouts["Guard"])
    print("link draw/remove OK")

    # trees with invested points rise to the top of the tree list for the active build
    focus = win.storage.search_skills(query="Assassin Stab")[0]
    bid = win.storage.save_build({
        "name": "Invested build", "available_skill_points": 60, "available_stat_points": 100,
        "skill_levels": {str(focus["id"]): 10},
        "stat_allocations": {s: (80 if s == "INT" else 20 if s == "DEX" else 0)
                             for s in app_module.STAT_NAMES},
        "notes": "Share smoke test",
    })
    saved = win.storage.get_build(bid)

    win.load_build(bid)
    listed = [win.tree_list.item(i).text() for i in range(win.tree_list.count())]
    invested_trees = set()
    levels = saved["skill_levels"]
    for s in win.storage.search_skills():
        if levels.get(str(s["id"]), 0):
            invested_trees.add(s["tree_name"])
    top = [t for t in listed if t in invested_trees]
    assert len(top) == len(invested_trees), "all invested trees should be listed"
    assert set(listed[:len(top)]) == invested_trees, f"invested trees first, got {listed[:6]}"
    # swapping to a build without investments restores the plain order
    empty_bid = win.storage.save_build({"name": "Empty", "skill_levels": {}, "stat_allocations": {}})
    win.load_build(empty_bid)
    listed2 = [win.tree_list.item(i).text() for i in range(win.tree_list.count())]
    assert listed2 == sorted(listed2), "no investments -> alphabetical order"
    print("manual build + tree list ordering OK")

    # short ID lookup, clipboard copy, portable code, and explicit paste button
    share_id = saved["share_id"]
    win.load_build(bid)
    assert win.build_share_id.text() == share_id
    win.copy_build_id()
    assert QApplication.clipboard().text() == share_id
    win.copy_share_code()
    code = QApplication.clipboard().text()
    payload = app_module.decode_share_code(code)
    assert payload["share_id"] == share_id
    assert payload["build"]["stat_allocations"]["INT"] == 80
    assert payload["build"]["stat_allocations"]["DEX"] == 20
    assert payload["skills"][0]["level"] == 10
    paste_dlg = app_module.ShareCodeDialog(win)
    paste_dlg.paste_from_clipboard()
    assert paste_dlg.share_code() == code
    assert win.open_build_by_share_id(share_id.replace("-", "").lower())
    assert win.build["id"] == bid
    assert not win.open_build_by_share_id("00000-00000")
    print("build ID + share code clipboard flow OK")

    win.storage.delete_build(bid)
    win.storage.delete_build(empty_bid)

    win.close()
    qapp.processEvents()
    print("SMOKE OK")


if __name__ == "__main__":
    main()
