"""Shared game-data export and guarded desktop update imports.

The desktop catalogue editor is the maintenance interface. A single exported snapshot produces
three generated files: the website's game_data.json and the desktop's two seed JSON files.
Build records are deliberately not part of this file and are never removed by an update import.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.tree_layout import tree_name_from_key

FORMAT = "toram-game-data"
VERSION = 1


def _json_list(value: str | None) -> list:
    try:
        parsed = json.loads(value or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _fingerprint(trees: list[dict[str, Any]]) -> str:
    raw = json.dumps(trees, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def export_game_data(storage, data_version: str) -> dict[str, Any]:
    """Snapshot the current desktop catalogue and layouts, including in-app edits."""
    version = (data_version or "").strip()
    if not version:
        raise ValueError("Enter a game-data version before exporting.")
    skills = storage.search_skills()
    layouts = storage.load_layouts()
    keys = {s["tree_key"] for s in skills} | set(layouts)
    trees = []
    for key in sorted(keys, key=lambda k: tree_name_from_key(k)):
        tree_skills = [s for s in skills if s["tree_key"] == key]
        layout = layouts.get(key, {})
        tree_name = (tree_skills[0]["tree_name"] if tree_skills else tree_name_from_key(key))
        trees.append({
            "key": key,
            "name": tree_name,
            "skills": [{
                "id": int(s["id"]), "skill_index": int(s["skill_index"]),
                "folder": s.get("folder"), "name": s["name"], "mp_cost": s.get("mp_cost"),
                "weapon_text": s.get("weapon_text") or "",
                "weapons": _json_list(s.get("weapons_json")),
                "passive": int(bool(s.get("passive"))),
                "description": s.get("description") or "",
                "captured_requirements": _json_list(s.get("captured_requirements_json")),
                "review": _json_list(s.get("review_json")),
                "source_level": s.get("source_level"),
            } for s in tree_skills],
            "nodes": [{"name": n["name"], "col": float(n["col"]), "row": float(n["row"])}
                      for n in layout.get("nodes", [])],
            "links": [{
                "parent": e["parent"], "child": e["child"],
                "status": e.get("status") or "unverified",
                "route": e.get("route") or "straight",
                "required_level": e.get("required_level"),
                "sources": list(e.get("sources") or []),
                "direction_conflict": bool(e.get("direction_conflict")),
            } for e in layout.get("edges", [])],
        })
    return {
        "format": FORMAT, "version": VERSION, "data_version": version,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "catalogue_fingerprint": _fingerprint(trees), "trees": trees,
    }


def validate_game_data(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("Not a Toram Build Studio game-data file.")
    if int(data.get("version", 0)) != VERSION:
        raise ValueError("Unsupported game-data version.")
    if not str(data.get("data_version") or "").strip():
        raise ValueError("The game-data file has no data_version.")
    trees = data.get("trees")
    if not isinstance(trees, list):
        raise ValueError("The game-data file has no valid tree list.")
    seen_keys = set()
    for tree in trees:
        if not isinstance(tree, dict) or not tree.get("key") or not tree.get("name"):
            raise ValueError("The game-data file contains an invalid tree.")
        if tree["key"] in seen_keys:
            raise ValueError(f"Duplicate skill tree: {tree['key']}")
        seen_keys.add(tree["key"])
        if not all(isinstance(tree.get(k), list) for k in ("skills", "nodes", "links")):
            raise ValueError(f"Tree {tree['name']} is missing skills, nodes, or links.")
        names = set()
        for skill in tree["skills"]:
            if not isinstance(skill, dict) or not skill.get("name"):
                raise ValueError(f"Tree {tree['name']} contains an invalid skill.")
            if skill["name"] in names:
                raise ValueError(f"Duplicate skill {skill['name']} in {tree['name']}.")
            names.add(skill["name"])
        for node in tree["nodes"]:
            if not isinstance(node, dict) or node.get("name") not in names:
                raise ValueError(f"Tree {tree['name']} has a position for an unknown skill.")
            float(node["col"]); float(node["row"])
        for link in tree["links"]:
            if not isinstance(link, dict) or link.get("parent") not in names or link.get("child") not in names:
                raise ValueError(f"Tree {tree['name']} has a link involving an unknown skill.")
    return data


def import_game_data(storage, data: dict[str, Any]) -> dict[str, int]:
    """Apply a full game-data update while preserving database skill IDs and every build.

    Existing catalogue rows and layouts for trees in the file are updated. Skills absent from the
    file are left alone, so a partial update cannot delete custom content. The UI makes a database
    backup and warns about local catalogue edits before calling this function.
    """
    validate_game_data(data)
    added = updated = unchanged = 0
    with storage.conn:
        for tree in data["trees"]:
            key, tree_name = tree["key"], tree["name"]
            storage.conn.execute("INSERT OR IGNORE INTO layout_trees(key,name) VALUES(?,?)", (key, tree_name))
            storage.conn.execute("UPDATE layout_trees SET name=? WHERE key=?", (tree_name, key))
            for skill in tree["skills"]:
                row = storage.conn.execute(
                    "SELECT * FROM skills WHERE tree_key=? AND name=?", (key, skill["name"])).fetchone()
                if row is None and skill.get("folder") is not None:
                    # Captured folder + index survive a corrected skill name.
                    row = storage.conn.execute(
                        "SELECT * FROM skills WHERE tree_key=? AND skill_index=? AND folder=?",
                        (key, int(skill.get("skill_index", 0)), skill["folder"])).fetchone()
                values = (
                    tree_name, int(skill.get("skill_index", 0)), skill.get("folder"), skill["name"],
                    skill.get("mp_cost"), skill.get("weapon_text") or "",
                    json.dumps(skill.get("weapons") or [], ensure_ascii=False),
                    int(bool(skill.get("passive"))), skill.get("description") or "",
                    json.dumps(skill.get("captured_requirements") or [], ensure_ascii=False),
                    json.dumps(skill.get("review") or [], ensure_ascii=False), skill.get("source_level"),
                )
                if row is None:
                    storage.conn.execute("""INSERT INTO skills
                        (tree_key,tree_name,skill_index,folder,name,mp_cost,weapon_text,weapons_json,passive,
                         description,captured_requirements_json,review_json,source_level)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", (key,) + values)
                    added += 1
                    continue
                changed = any((
                    row["tree_name"] != values[0], row["skill_index"] != values[1],
                    row["folder"] != values[2], row["name"] != values[3], row["mp_cost"] != values[4],
                    (row["weapon_text"] or "") != values[5], row["weapons_json"] != values[6],
                    row["passive"] != values[7], (row["description"] or "") != values[8],
                    row["captured_requirements_json"] != values[9], row["review_json"] != values[10],
                    row["source_level"] != values[11],
                ))
                if not changed:
                    unchanged += 1
                    continue
                old_name = row["name"]
                storage.conn.execute("""UPDATE skills SET tree_name=?,skill_index=?,folder=?,name=?,mp_cost=?,
                    weapon_text=?,weapons_json=?,passive=?,description=?,captured_requirements_json=?,review_json=?,
                    source_level=? WHERE id=?""", values + (row["id"],))
                if old_name != skill["name"]:
                    storage.conn.execute("UPDATE layout_nodes SET name=? WHERE tree_key=? AND name=?",
                                         (skill["name"], key, old_name))
                    storage.conn.execute("UPDATE layout_links SET parent_name=? WHERE tree_key=? AND parent_name=?",
                                         (skill["name"], key, old_name))
                    storage.conn.execute("UPDATE layout_links SET child_name=? WHERE tree_key=? AND child_name=?",
                                         (skill["name"], key, old_name))
                updated += 1
            # Layouts are a snapshot for each supplied tree. No builds reference layout row IDs.
            storage.conn.execute("DELETE FROM layout_links WHERE tree_key=?", (key,))
            storage.conn.execute("DELETE FROM layout_nodes WHERE tree_key=?", (key,))
            for node in tree["nodes"]:
                storage.conn.execute("INSERT INTO layout_nodes(tree_key,name,col,row) VALUES(?,?,?,?)",
                                     (key, node["name"], float(node["col"]), float(node["row"])))
            for link in tree["links"]:
                storage.conn.execute("""INSERT OR IGNORE INTO layout_links
                    (tree_key,parent_name,child_name,status,route,required_level,sources_json,direction_conflict)
                    VALUES (?,?,?,?,?,?,?,?)""", (
                    key, link["parent"], link["child"], link.get("status") or "unverified",
                    link.get("route") or "straight", link.get("required_level"),
                    json.dumps(link.get("sources") or [], ensure_ascii=False),
                    int(bool(link.get("direction_conflict"))),
                ))
        for meta_key, value in (("game_data_version", data["data_version"]),
                                ("game_data_fingerprint", data.get("catalogue_fingerprint") or "")):
            storage.conn.execute("INSERT INTO meta(key,value) VALUES(?,?) "
                                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (meta_key, value))
    return {"added": added, "updated": updated, "unchanged": unchanged, "trees": len(data["trees"])}


def skills_source_from_game_data(data: dict[str, Any]) -> dict[str, Any]:
    """Convert a shared snapshot to the desktop's original skills_source.json schema."""
    validate_game_data(data)
    out = {}
    for tree in data["trees"]:
        out[tree["key"]] = {"skills": [{
            "index": s.get("skill_index", 0), "folder": s.get("folder"), "name": s["name"],
            "mp_cost": s.get("mp_cost"), "weapon": s.get("weapon_text") or "",
            "weapons": s.get("weapons") or [], "passive": bool(s.get("passive")),
            "pages": ([{"description": s.get("description")}] if s.get("description") else []),
            "requires": s.get("captured_requirements") or [], "needs_review": s.get("review") or [],
            "level": s.get("source_level"),
        } for s in tree["skills"]]}
    return out


def layout_source_from_game_data(data: dict[str, Any]) -> dict[str, Any]:
    """Convert a shared snapshot to the desktop's skill_layouts.json schema."""
    validate_game_data(data)
    return {tree["key"]: {"nodes": tree["nodes"], "edges": tree["links"], "unplaced": []}
            for tree in data["trees"]}


def write_release_data(storage, directory: Path, data_version: str) -> dict[str, Path]:
    """Write all generated desktop and website inputs below a chosen project/release folder."""
    data = export_game_data(storage, data_version)
    directory = Path(directory)
    paths = {
        "game_data": directory / "web" / "data" / "game_data.json",
        "skills_source": directory / "data" / "skills_source.json",
        "skill_layouts": directory / "data" / "skill_layouts.json",
        "release_info": directory / "release_info.json",
    }
    payloads = {
        "game_data": data,
        "skills_source": skills_source_from_game_data(data),
        "skill_layouts": layout_source_from_game_data(data),
        "release_info": {k: data[k] for k in
                         ("format", "version", "data_version", "generated_at", "catalogue_fingerprint")},
    }
    for name, path in paths.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payloads[name], ensure_ascii=False, indent=2), encoding="utf-8")
    return paths
