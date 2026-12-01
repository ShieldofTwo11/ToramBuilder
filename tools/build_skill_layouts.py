"""
Merge the three independent readings of every skill tree into data/skill_layouts.json.

Sources for each prerequisite link:
  screenshot : toram_layout.py   - line detection on the main tree screenshot(s)
  minimap    : toram_minimap.py  - line detection on the in-game minimap
  ocr        : skills.json       - the "requires" text OCR'd from the skill tooltips

A link is "confirmed" when at least two sources agree on the same two skills (and not on opposite
directions). Everything else is "unverified" and drawn dashed in the app. Nothing is invented: a link
that no source saw is not included.

Usage (from the folder that holds toram_captures/):
    python build_skill_layouts.py <captures_folder> <output_json>
"""
import json
import sys
from pathlib import Path


def merge_tree(tree_dir: Path) -> dict | None:
    lf = tree_dir / "layout.json"
    if not lf.exists():
        return None
    layout = json.loads(lf.read_text(encoding="utf-8"))
    mm = json.loads((tree_dir / "minimap.json").read_text(encoding="utf-8")) if (tree_dir / "minimap.json").exists() else {"edges": []}
    skills = json.loads((tree_dir / "skills.json").read_text(encoding="utf-8"))["skills"]
    pos = {n["name"]: (n["col"], n["row"]) for n in layout["nodes"]}

    found: dict[frozenset, dict] = {}

    def add(source, parent, child, extra=None):
        if parent not in pos or child not in pos or parent == child:
            return
        e = found.setdefault(frozenset((parent, child)), {"dirs": {}, "sources": [], "route": None, "ocr_level": None})
        e["dirs"].setdefault((parent, child), []).append(source)
        if source not in e["sources"]:
            e["sources"].append(source)
        if extra:
            if extra.get("route") and (e["route"] is None or source == "minimap"):
                e["route"] = extra["route"]
            if extra.get("level") is not None:
                e["ocr_level"] = extra["level"]

    for e in layout["edges"]:
        add("screenshot", e["parent"], e["child"], {"route": e.get("route")})
    for e in mm["edges"]:
        add("minimap", e["parent"], e["child"], {"route": e.get("route")})
    for s in skills:
        for r in s.get("requires") or []:
            add("ocr", r["skill"], s["name"], {"level": r.get("level")})

    edges = []
    for pair, e in found.items():
        dirs = e["dirs"]
        conflict = len(dirs) > 1
        if "ocr" in e["sources"] and any("ocr" in v for v in dirs.values()):
            parent, child = next(k for k, v in dirs.items() if "ocr" in v)       # OCR names the prerequisite explicitly
            if conflict and len(e["sources"]) > 1 and not all(len(v) and "ocr" in v for v in dirs.values()):
                conflict = any(("ocr" not in v) for v in dirs.values())
        else:
            parent, child = max(dirs.items(), key=lambda kv: len(kv[1]))[0]
        (pc, pr), (cc, cr) = pos[parent], pos[child]
        route = e["route"] or ("straight" if pc == cc or pr == cr else "elbow")
        n_src = len(e["sources"])
        status = "confirmed" if (n_src >= 2 and not conflict) else "unverified"
        edges.append({"parent": parent, "child": child, "required_level": e["ocr_level"],
                      "sources": sorted(e["sources"]), "status": status, "route": route,
                      "direction_conflict": conflict})
    edges.sort(key=lambda x: (pos[x["parent"]][1], pos[x["parent"]][0], pos[x["child"]][1], pos[x["child"]][0]))
    skill_names = [s["name"] for s in skills]
    return {"nodes": [{"name": n["name"], "col": n["col"], "row": n["row"], "name_match_score": n["score"]} for n in layout["nodes"]],
            "edges": edges,
            "unplaced": [n for n in skill_names if n not in pos],
            "screenshots": layout.get("screenshots", 1)}


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "toram_captures")
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "skill_layouts.json")
    result = {}
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        t = merge_tree(d)
        if t:
            result[d.name] = t
            c = sum(e["status"] == "confirmed" for e in t["edges"])
            print(f"{d.name:22} nodes={len(t['nodes']):2} links={len(t['edges']):2} confirmed={c:2} unverified={len(t['edges'])-c:2} unplaced={t['unplaced']}")
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
