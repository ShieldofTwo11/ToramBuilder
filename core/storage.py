from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.rules import STAT_NAMES
from core.text import clean_description

APP_NAME = "ToramBuildStudio"

# Crockford-style alphabet: no I/L/O/U so codes stay readable when shared
_SHARE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_share_id() -> str:
    """Random share id for a build, e.g. K7M2X-9Q4TD."""
    body = "".join(secrets.choice(_SHARE_ALPHABET) for _ in range(10))
    return f"{body[:5]}-{body[5:]}"


def normalize_share_id(code: str) -> str:
    cleaned = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    if len(cleaned) == 10:
        return f"{cleaned[:5]}-{cleaned[5:]}"
    return (code or "").upper().strip()


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return app_data_dir() / "toram_builds.sqlite3"


class Storage:
    def __init__(self, db_path: Path | None = None):
        self.path = db_path or database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self._create_schema()

    def _create_schema(self) -> None:
        self.conn.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS skills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tree_key TEXT NOT NULL,
            tree_name TEXT NOT NULL,
            skill_index INTEGER NOT NULL,
            folder TEXT,
            name TEXT NOT NULL,
            mp_cost INTEGER,
            weapon_text TEXT,
            weapons_json TEXT NOT NULL DEFAULT '[]',
            passive INTEGER NOT NULL DEFAULT 0,
            description TEXT,
            captured_requirements_json TEXT NOT NULL DEFAULT '[]',
            review_json TEXT NOT NULL DEFAULT '[]',
            source_level INTEGER,
            UNIQUE(tree_key, skill_index, name)
        );
        CREATE INDEX IF NOT EXISTS idx_skills_tree ON skills(tree_name, skill_index);
        CREATE INDEX IF NOT EXISTS idx_skills_name ON skills(name);
        CREATE TABLE IF NOT EXISTS builds (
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
        CREATE TABLE IF NOT EXISTS layout_trees (
            key TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS layout_nodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tree_key TEXT NOT NULL REFERENCES layout_trees(key) ON DELETE CASCADE,
            name TEXT NOT NULL,
            col REAL NOT NULL,
            row REAL NOT NULL,
            UNIQUE(tree_key, name)
        );
        CREATE TABLE IF NOT EXISTS layout_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tree_key TEXT NOT NULL REFERENCES layout_trees(key) ON DELETE CASCADE,
            parent_name TEXT NOT NULL,
            child_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'unverified',
            route TEXT NOT NULL DEFAULT 'straight',
            required_level INTEGER,
            sources_json TEXT NOT NULL DEFAULT '[]',
            direction_conflict INTEGER NOT NULL DEFAULT 0,
            UNIQUE(tree_key, parent_name, child_name)
        );
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """)
        # build share ids (added in 0.3.0): migrate older databases and backfill codes
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(builds)")}
        if "share_id" not in cols:
            self.conn.execute("ALTER TABLE builds ADD COLUMN share_id TEXT")
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_builds_share_id ON builds(share_id)")
        for r in self.conn.execute("SELECT id FROM builds WHERE share_id IS NULL OR share_id=''").fetchall():
            while True:
                code = new_share_id()
                if not self.conn.execute("SELECT 1 FROM builds WHERE share_id=?", (code,)).fetchone():
                    self.conn.execute("UPDATE builds SET share_id=? WHERE id=?", (code, r["id"]))
                    break
        self.conn.commit()

    # ------------------------------------------------------------------ meta
    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT INTO meta(key,value) VALUES(?,?) "
                          "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        self.conn.commit()

    # ------------------------------------------------------------------ layout import/export
    def import_layouts(self, path: Path) -> bool:
        """Import data/skill_layouts.json into the database. Re-imports when the file's
        fingerprint changes. Returns True when the stored layouts changed."""
        try:
            raw_bytes = path.read_bytes()
        except OSError:
            return False
        fingerprint = hashlib.sha256(raw_bytes).hexdigest()
        if self.get_meta("layouts_fingerprint") == fingerprint:
            return False
        raw = json.loads(raw_bytes.decode("utf-8"))
        with self.conn:
            self.conn.execute("PRAGMA foreign_keys = ON")
            self.conn.execute("DELETE FROM layout_links")
            self.conn.execute("DELETE FROM layout_nodes")
            self.conn.execute("DELETE FROM layout_trees")
            for key, tree in raw.items():
                tree_name = key.replace("_", " ").removesuffix(" Skill")
                self.conn.execute("INSERT OR IGNORE INTO layout_trees(key,name) VALUES(?,?)", (key, tree_name))
                for n in tree.get("nodes", []):
                    self.conn.execute("INSERT OR IGNORE INTO layout_nodes(tree_key,name,col,row) VALUES(?,?,?,?)",
                                      (key, n["name"], float(n["col"]), float(n["row"])))
                for e in tree.get("edges", []):
                    names = {n["name"] for n in tree.get("nodes", [])}
                    if e["parent"] not in names or e["child"] not in names or e["parent"] == e["child"]:
                        continue
                    self.conn.execute("""INSERT OR IGNORE INTO layout_links
                        (tree_key,parent_name,child_name,status,route,required_level,sources_json,direction_conflict)
                        VALUES (?,?,?,?,?,?,?,?)""",
                        (key, e["parent"], e["child"], e.get("status") or "unverified",
                         e.get("route") or "straight", e.get("required_level"),
                         json.dumps(e.get("sources") or [], ensure_ascii=False),
                         int(bool(e.get("direction_conflict")))))
        self.set_meta("layouts_fingerprint", fingerprint)
        return True

    def load_layouts(self) -> dict[str, dict]:
        """Stored layouts in the same shape as data/skill_layouts.json (for tree_layout.layouts_from_dict)."""
        out: dict[str, dict] = {}
        for t in self.conn.execute("SELECT key FROM layout_trees ORDER BY key").fetchall():
            key = t[0]
            nodes = [dict(r) for r in self.conn.execute(
                "SELECT name, col, row FROM layout_nodes WHERE tree_key=? ORDER BY col, row", (key,))]
            edges = []
            for r in self.conn.execute(
                    "SELECT parent_name, child_name, status, route, required_level, sources_json, direction_conflict "
                    "FROM layout_links WHERE tree_key=?", (key,)):
                edges.append({"parent": r["parent_name"], "child": r["child_name"], "status": r["status"],
                              "route": r["route"], "required_level": r["required_level"],
                              "sources": json.loads(r["sources_json"]),
                              "direction_conflict": bool(r["direction_conflict"])})
            out[key] = {"nodes": nodes, "edges": edges, "unplaced": []}
        return out

    def layout_trees_keys(self) -> list[tuple[str, str]]:
        return [(r["key"], r["name"]) for r in
                self.conn.execute("SELECT key, name FROM layout_trees ORDER BY key")]

    # ------------------------------------------------------------------ layout node/link editing
    def set_node_position(self, tree_key: str, name: str, col: float, row: float) -> None:
        with self.conn:
            self.conn.execute("""INSERT INTO layout_nodes(tree_key,name,col,row) VALUES(?,?,?,?)
                                 ON CONFLICT(tree_key,name) DO UPDATE SET col=excluded.col, row=excluded.row""",
                              (tree_key, name, float(col), float(row)))

    def remove_node(self, tree_key: str, name: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM layout_nodes WHERE tree_key=? AND name=?", (tree_key, name))
            self.conn.execute("DELETE FROM layout_links WHERE tree_key=? AND (parent_name=? OR child_name=?)",
                              (tree_key, name, name))

    def rename_node(self, tree_key: str, old: str, new: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE layout_nodes SET name=? WHERE tree_key=? AND name=?", (new, tree_key, old))
            self.conn.execute("UPDATE layout_links SET parent_name=? WHERE tree_key=? AND parent_name=?",
                              (new, tree_key, old))
            self.conn.execute("UPDATE layout_links SET child_name=? WHERE tree_key=? AND child_name=?",
                              (new, tree_key, old))

    def upsert_link(self, tree_key: str, parent: str, child: str, status: str = "unverified",
                    required_level: int | None = None, sources: list[str] | None = None,
                    route: str = "straight", tree_name: str | None = None) -> None:
        if parent == child:
            return
        if tree_name:
            self._ensure_tree_row(tree_key, tree_name)
        with self.conn:
            self.conn.execute("""INSERT INTO layout_links
                (tree_key,parent_name,child_name,status,route,required_level,sources_json,direction_conflict)
                VALUES (?,?,?,?,?,?,?,0)
                ON CONFLICT(tree_key,parent_name,child_name) DO UPDATE SET
                  status=excluded.status, required_level=excluded.required_level""",
                (tree_key, parent, child, status, route, required_level,
                 json.dumps(sources or ["manual"], ensure_ascii=False)))

    def remove_link(self, tree_key: str, parent: str, child: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM layout_links WHERE tree_key=? AND parent_name=? AND child_name=?",
                              (tree_key, parent, child))

    def incoming_links(self, tree_key: str, child: str) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute(
            "SELECT parent_name, status, required_level, sources_json FROM layout_links "
            "WHERE tree_key=? AND child_name=?", (tree_key, child))]

    # ------------------------------------------------------------------ skill editing
    def next_skill_index(self, tree_key: str) -> int:
        row = self.conn.execute("SELECT COALESCE(MAX(skill_index), 0) FROM skills WHERE tree_key=?",
                                (tree_key,)).fetchone()
        return int(row[0]) + 1

    def add_skill(self, tree_key: str, tree_name: str, name: str, *, mp_cost: int | None = None,
                  passive: bool = False, weapon_text: str = "", description: str = "",
                  col: int | None = None, row: int | None = None) -> int:
        cur = self.conn.execute("""INSERT INTO skills
            (tree_key,tree_name,skill_index,folder,name,mp_cost,weapon_text,weapons_json,passive,
             description,captured_requirements_json,review_json,source_level)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (tree_key, tree_name, self.next_skill_index(tree_key), None, name, mp_cost,
             weapon_text, json.dumps([w.strip() for w in weapon_text.split(",") if w.strip()],
                                     ensure_ascii=False),
             int(bool(passive)), description, "[]", "[]", None))
        self.conn.commit()
        skill_id = int(cur.lastrowid)
        self._ensure_tree_row(tree_key, tree_name)
        if col is not None and row is not None:
            self.set_node_position(tree_key, name, col, row)
        return skill_id

    def _ensure_tree_row(self, tree_key: str, tree_name: str) -> None:
        self.conn.execute("INSERT OR IGNORE INTO layout_trees(key,name) VALUES(?,?)", (tree_key, tree_name))
        self.conn.commit()

    def update_skill(self, skill_id: int, *, name: str | None = None, mp_cost: int | None = None,
                     mark_mp_unknown: bool = False, passive: bool | None = None,
                     weapon_text: str | None = None, description: str | None = None,
                     col: int | None = None, row: int | None = None,
                     move_node: bool = False) -> None:
        row_ = self.conn.execute("SELECT * FROM skills WHERE id=?", (skill_id,)).fetchone()
        if not row_:
            return
        sets, args = [], []
        if name is not None and name != row_["name"]:
            sets.append("name=?"); args.append(name)
        if mark_mp_unknown:
            sets.append("mp_cost=NULL")
        elif mp_cost is not None:
            sets.append("mp_cost=?"); args.append(int(mp_cost))
        if passive is not None:
            sets.append("passive=?"); args.append(int(bool(passive)))
        if weapon_text is not None:
            sets.append("weapon_text=?"); args.append(weapon_text)
            sets.append("weapons_json=?")
            args.append(json.dumps([w.strip() for w in weapon_text.split(",") if w.strip()],
                                   ensure_ascii=False))
        if description is not None:
            sets.append("description=?"); args.append(description)
        if sets:
            args.append(skill_id)
            self.conn.execute(f"UPDATE skills SET {', '.join(sets)} WHERE id=?", args)
            self.conn.commit()
        if name is not None and name != row_["name"]:
            self.rename_node(row_["tree_key"], row_["name"], name)
        if move_node and col is not None and row is not None:
            self.set_node_position(row_["tree_key"], name if name is not None else row_["name"], col, row)

    def delete_skill(self, skill_id: int) -> None:
        row_ = self.conn.execute("SELECT * FROM skills WHERE id=?", (skill_id,)).fetchone()
        if not row_:
            return
        with self.conn:
            self.conn.execute("DELETE FROM skills WHERE id=?", (skill_id,))
            self.conn.execute("DELETE FROM layout_nodes WHERE tree_key=? AND name=?", (row_["tree_key"], row_["name"]))
            self.conn.execute("DELETE FROM layout_links WHERE tree_key=? AND (parent_name=? OR child_name=?)",
                              (row_["tree_key"], row_["name"], row_["name"]))
            for b in self.conn.execute("SELECT id, skill_levels_json FROM builds").fetchall():
                levels = json.loads(b["skill_levels_json"])
                if str(skill_id) in levels:
                    levels.pop(str(skill_id), None)
                    self.conn.execute("UPDATE builds SET skill_levels_json=? WHERE id=?",
                                      (json.dumps(levels), b["id"]))
        self.conn.commit()

    def import_skill_source(self, source_path: Path) -> int:
        """Import the captured OCR catalogue. OCR prerequisites are retained as evidence, not enforced.

        Runs fully only the first time; afterwards it is re-run whenever the source file's
        fingerprint changes, adding skills that are new (existing rows and their ids are kept)."""
        try:
            raw_bytes = source_path.read_bytes()
        except OSError:
            return self.conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0]
        fingerprint = hashlib.sha256(raw_bytes).hexdigest()
        if self.get_meta("skills_fingerprint") == fingerprint:
            return self.conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0]
        raw = json.loads(raw_bytes.decode("utf-8"))
        rows = []
        for tree_key, tree_data in raw.items():
            tree_name = tree_key.replace("_", " ").removesuffix(" Skill")
            for skill in tree_data.get("skills", []):
                pages = skill.get("pages") or []
                descriptions = []
                for page in pages:
                    desc = (page.get("description") or "").strip()
                    if desc and desc not in descriptions:
                        descriptions.append(desc)
                description = clean_description("\n\n".join(descriptions))
                rows.append((
                    tree_key, tree_name, int(skill.get("index", 0)), skill.get("folder"),
                    skill.get("name") or "Unnamed skill", skill.get("mp_cost"),
                    skill.get("weapon"), json.dumps(skill.get("weapons") or [], ensure_ascii=False),
                    int(bool(skill.get("passive"))), description,
                    json.dumps(skill.get("requires") or [], ensure_ascii=False),
                    json.dumps(skill.get("needs_review") or [], ensure_ascii=False),
                    skill.get("level")
                ))
        self.conn.executemany("""INSERT OR IGNORE INTO skills
            (tree_key,tree_name,skill_index,folder,name,mp_cost,weapon_text,weapons_json,passive,
             description,captured_requirements_json,review_json,source_level)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
        self.set_meta("skills_fingerprint", fingerprint)
        self.conn.commit()
        return self.conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0]

    def list_trees(self) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT DISTINCT tree_name FROM skills ORDER BY tree_name")]

    def cleanup_descriptions(self) -> int:
        """One-time pass that cleans OCR artifacts out of already-imported descriptions."""
        rows = self.conn.execute("SELECT id, description FROM skills WHERE description IS NOT NULL").fetchall()
        changed = 0
        with self.conn:
            for r in rows:
                cleaned = clean_description(r["description"])
                if cleaned != r["description"]:
                    self.conn.execute("UPDATE skills SET description=? WHERE id=?", (cleaned, r["id"]))
                    changed += 1
        return changed

    def search_skills(self, tree: str | None = None, query: str = "") -> list[dict[str, Any]]:
        sql = "SELECT * FROM skills WHERE 1=1"
        args: list[Any] = []
        if tree and tree != "All skill trees":
            sql += " AND tree_name=?"; args.append(tree)
        if query.strip():
            sql += " AND (name LIKE ? OR description LIKE ? OR tree_name LIKE ?)"
            q = f"%{query.strip()}%"; args.extend([q, q, q])
        sql += " ORDER BY tree_name, skill_index, name"
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def get_skill(self, skill_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM skills WHERE id=?", (skill_id,)).fetchone()
        return dict(row) if row else None

    def list_builds(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM builds ORDER BY updated_at DESC, id DESC").fetchall()]

    def get_build(self, build_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM builds WHERE id=?", (build_id,)).fetchone()
        if not row: return None
        item = dict(row)
        item["skill_levels"] = json.loads(item.pop("skill_levels_json"))
        item["stat_allocations"] = json.loads(item.pop("stat_allocations_json"))
        return item

    def get_build_by_share_id(self, code: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT id FROM builds WHERE share_id=?",
                                (normalize_share_id(code),)).fetchone()
        return self.get_build(row[0]) if row else None

    def save_build(self, build: dict[str, Any]) -> int:
        values = (
            build.get("name") or "Untitled build", build.get("character_name", ""),
            build.get("status", "In Progress"), max(0, int(build.get("available_skill_points", 0))),
            max(0, int(build.get("available_stat_points", 0))),
            json.dumps(build.get("skill_levels", {})),
            json.dumps(build.get("stat_allocations", {})), build.get("notes", "")
        )
        if build.get("id"):
            self.conn.execute("""UPDATE builds SET name=?,character_name=?,status=?,available_skill_points=?,
                available_stat_points=?,skill_levels_json=?,stat_allocations_json=?,notes=?,updated_at=CURRENT_TIMESTAMP
                WHERE id=?""", values + (build["id"],))
            build_id = int(build["id"])
        else:
            share_id = build.get("share_id") or new_share_id()
            cur = self.conn.execute("""INSERT INTO builds
                (name,character_name,status,available_skill_points,available_stat_points,skill_levels_json,stat_allocations_json,notes,share_id)
                VALUES (?,?,?,?,?,?,?,?,?)""", values + (share_id,))
            build_id = int(cur.lastrowid)
        self.conn.commit()
        return build_id

    # ------------------------------------------------------------------ share / export
    def export_build(self, build_id: int) -> dict[str, Any] | None:
        """A portable, shareable snapshot of a build (skill references included)."""
        build = self.get_build(build_id)
        if not build:
            return None
        skills = []
        for sid, level in build["skill_levels"].items():
            s = self.get_skill(int(sid))
            if s:
                skills.append({"id": s["id"], "tree_key": s["tree_key"], "skill_index": s["skill_index"],
                               "name": s["name"], "level": int(level)})
        return {"format": "toram-build-share", "version": 1,
                "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "catalogue_fingerprint": self.get_meta("skills_fingerprint"),
                "share_id": build.get("share_id") or new_share_id(),
                "build": {"name": build["name"], "character_name": build["character_name"],
                          "status": build["status"],
                          "available_skill_points": build["available_skill_points"],
                          "available_stat_points": build["available_stat_points"],
                          "stat_allocations": build["stat_allocations"], "notes": build["notes"]},
                "skills": skills}

    def import_build(self, data: dict[str, Any]) -> dict[str, Any]:
        """Import an exported build. Skills are matched by id when the catalogue fingerprint
        matches, otherwise by tree + name. Re-importing a share id updates that build."""
        if not isinstance(data, dict) or data.get("format") != "toram-build-share":
            raise ValueError("Not a Toram Build Studio share file.")
        if int(data.get("version", 0)) != 1:
            raise ValueError("Unsupported share file version.")
        share_id = normalize_share_id(data.get("share_id") or "") or new_share_id()
        payload = data.get("build") or {}
        entries = data.get("skills") or []
        if not isinstance(payload, dict) or not isinstance(entries, list):
            raise ValueError("The share file has an invalid build structure.")
        fp_same = bool(data.get("catalogue_fingerprint")) and \
            data.get("catalogue_fingerprint") == self.get_meta("skills_fingerprint")
        levels: dict[str, int] = {}
        missing: list[str] = []
        for e in entries:
            if not isinstance(e, dict):
                raise ValueError("The share file contains an invalid skill entry.")
            target = None
            if fp_same:
                row = self.get_skill(int(e.get("id", 0)))
                if row and row["tree_key"] == e.get("tree_key") and row["name"] == e.get("name"):
                    target = row
            if target is None:
                row = self.conn.execute(
                    "SELECT id FROM skills WHERE tree_key=? AND name=?",
                    (e.get("tree_key"), e.get("name"))).fetchone()
                target = {"id": row[0]} if row else None
            if target:
                levels[str(target["id"])] = int(e.get("level", 0))
            else:
                missing.append(str(e.get("name")))
        existing = self.get_build_by_share_id(share_id)
        raw_stats = payload.get("stat_allocations") or {}
        if not isinstance(raw_stats, dict):
            raise ValueError("The share file has invalid stat allocations.")
        build = {"name": payload.get("name") or "Imported build",
                 "character_name": payload.get("character_name", ""),
                 "status": payload.get("status", "In Progress"),
                 "available_skill_points": max(0, int(payload.get("available_skill_points", 0))),
                 "available_stat_points": max(0, int(payload.get("available_stat_points", 0))),
                 "skill_levels": levels,
                 "stat_allocations": {name: max(0, int(raw_stats.get(name, 0) or 0))
                                      for name in STAT_NAMES},
                 "notes": payload.get("notes", "")}
        if existing:
            build["id"] = existing["id"]
            build["share_id"] = share_id
            build_id = self.save_build(build)
            replaced = True
        else:
            build["share_id"] = share_id
            build_id = self.save_build(build)
            replaced = False
        return {"build_id": build_id, "replaced": replaced,
                "matched_by_fingerprint": fp_same, "missing_skills": missing}

    def delete_build(self, build_id: int) -> None:
        self.conn.execute("DELETE FROM builds WHERE id=?", (build_id,))
        self.conn.commit()

    def backup_to(self, destination: Path) -> Path:
        """Create a consistent SQLite backup while the app is open."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(destination) as target:
            self.conn.backup(target)
        return destination

    def close(self) -> None:
        self.conn.close()
