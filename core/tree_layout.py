"""Skill-tree layout and prerequisite logic. Pure Python (no GUI imports) so the website can reuse it.

Layout data (data/skill_layouts.json) is reconstructed from the captured tree screenshots, the in-game
minimap and the OCR'd tooltips by tools/build_skill_layouts.py. Each link carries a status:

  confirmed  - at least two independent sources agree on it
  unverified - seen by only one source (or the sources disagree on direction); shown dashed, still used
               for warnings but labelled as unverified
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PREREQ_LEVEL = 5      # project rule: a child unlocks when its parent is at least level 5
Point = tuple[float, float]   # (column, row) in grid units; rows are half-steps of the in-game grid


def tree_name_from_key(tree_key: str) -> str:
    return tree_key.replace("_", " ").removesuffix(" Skill")


@dataclass
class Link:
    parent: str
    child: str
    status: str                       # "confirmed" | "unverified"
    route: str                        # "straight" | "elbow" | "mid"
    required_level: int | None        # from OCR when it was read, else None -> DEFAULT_PREREQ_LEVEL
    sources: list[str] = field(default_factory=list)
    direction_conflict: bool = False

    @property
    def needed(self) -> int:
        return self.required_level or DEFAULT_PREREQ_LEVEL


@dataclass
class TreeLayout:
    key: str
    name: str
    nodes: dict[str, tuple[int, int]]     # skill name -> (col, row)
    links: list[Link]
    unplaced: list[str]

    def parents_of(self, skill: str) -> list[Link]:
        return [l for l in self.links if l.child == skill]

    def children_of(self, skill: str) -> list[Link]:
        return [l for l in self.links if l.parent == skill]

    def polyline(self, link: Link) -> list[Point]:
        """Corner points of the connector, in grid units (vertical segment sits on the parent's column)."""
        (pc, pr), (cc, cr) = self.nodes[link.parent], self.nodes[link.child]
        if link.route == "mid" and pc != cc:
            mx = (pc + cc) / 2
            return [(pc, pr), (mx, pr), (mx, cr), (cc, cr)]
        if link.route == "elbow" and pc != cc and pr != cr:
            return [(pc, pr), (pc, cr), (cc, cr)]
        return [(pc, pr), (cc, cr)]


def layouts_from_dict(raw: dict) -> dict[str, TreeLayout]:
    """Parse layout data in the data/skill_layouts.json shape (also used for rows loaded from the DB)."""
    out: dict[str, TreeLayout] = {}
    for key, t in raw.items():
        nodes = {n["name"]: (float(n["col"]), float(n["row"])) for n in t.get("nodes", [])}
        links = [Link(parent=e["parent"], child=e["child"], status=e.get("status") or "unverified",
                      route=e.get("route") or "straight",
                      required_level=e.get("required_level"), sources=list(e.get("sources", [])),
                      direction_conflict=bool(e.get("direction_conflict")))
                 for e in t.get("edges", []) if e["parent"] in nodes and e["child"] in nodes]
        out[tree_name_from_key(key)] = TreeLayout(key, tree_name_from_key(key), nodes, links,
                                                  list(t.get("unplaced", [])))
    return out


def load_layouts(path: Path) -> dict[str, TreeLayout]:
    """Returns layouts keyed by display tree name (e.g. "Dual Sword")."""
    return layouts_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def link_satisfied(link: Link, levels: dict[str, int]) -> bool:
    return int(levels.get(link.parent, 0)) >= link.needed


def skill_state(layout: TreeLayout, skill: str, levels: dict[str, int]) -> str:
    """"root" (no prerequisites), "unlocked", or "locked" (has prerequisites and none are met)."""
    incoming = layout.parents_of(skill)
    if not incoming:
        return "root"
    return "unlocked" if any(link_satisfied(l, levels) for l in incoming) else "locked"


def prerequisite_warnings(layout: TreeLayout, levels: dict[str, int]) -> list[str]:
    """Warnings (never blocks) for invested skills whose prerequisite is not met.

    A skill counts as unlocked if any one of its incoming links is satisfied, because it is not yet known
    whether the game ever requires several parents at once.
    """
    warnings = []
    for skill in layout.nodes:
        lvl = int(levels.get(skill, 0))
        if lvl <= 0 or skill_state(layout, skill, levels) != "locked":
            continue
        parts = []
        for l in layout.parents_of(skill):
            have = int(levels.get(l.parent, 0))
            tag = "" if l.status == "confirmed" else " (unverified link)"
            parts.append(f"{l.parent} Lv{l.needed}{tag} - currently Lv{have}")
        warnings.append(f"{skill} is at Lv{lvl} but needs " + " or ".join(parts))
    return warnings


def describe_links(layout: TreeLayout, skill: str, levels: dict[str, int] | None = None) -> dict[str, list[str]]:
    levels = levels or {}
    requires = []
    for l in layout.parents_of(skill):
        met = " ✔" if link_satisfied(l, levels) else ""
        tag = "confirmed" if l.status == "confirmed" else "UNVERIFIED"
        requires.append(f"{l.parent} at Lv{l.needed} ({tag}: {', '.join(l.sources)}){met}")
    leads = [f"{l.child} ({'confirmed' if l.status == 'confirmed' else 'UNVERIFIED'})" for l in layout.children_of(skill)]
    return {"requires": requires, "leads_to": leads}


def grid_bounds(layout: TreeLayout) -> tuple[int, int]:
    cols = max((c for c, _ in layout.nodes.values()), default=0)
    rows = max((r for _, r in layout.nodes.values()), default=0)
    return cols, rows
