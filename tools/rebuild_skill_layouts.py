"""
Rebuild data/skill_layouts.json from the regenerated per-tree layouts.

Inputs per tree folder in toram_captures/:
  layout.json  - toram_layout.py output: corrected skill positions (OCR/button based) and
                 raw screenshot line-evidence edges
  skills.json  - toram_process.py output: OCR'd tooltip catalogue, including "requires" text

Carried over from the previous data/skill_layouts.json (as its own evidence source, tagged
"previous"): prerequisite links, their sources ("minimap" etc.), status and required_level.
A link is "confirmed" when at least two independent sources agree and there is no direction
conflict; everything else stays "unverified" and is drawn dashed in the app.

Nodes the tree screenshots show but the tooltip catalogue missed (e.g. a skill whose info page
was never captured) are kept as nodes with an "extras" entry - the app hides them until the
skill is added, then they snap into place.

Usage (from anywhere):
    python rebuild_skill_layouts.py <captures_folder> <previous_skill_layouts.json> <output_json>
"""
import json
import sys
from pathlib import Path


def merge_tree(tree_dir: Path, previous: dict) -> dict | None:
    lf = tree_dir / "layout.json"
    if not lf.exists():
        return None
    layout = json.loads(lf.read_text(encoding="utf-8"))
    skills = json.loads((tree_dir / "skills.json").read_text(encoding="utf-8"))["skills"]
    pos = {n["name"]: (n["col"], n["row"]) for n in layout["nodes"]}

    found: dict[frozenset, dict] = {}

    def add(source, parent, child, weight=1, extra=None):
        if parent not in pos or child not in pos or parent == child:
            return
        e = found.setdefault(frozenset((parent, child)),
                             {"dirs": {}, "sources": [], "ocr_level": None})
        e["dirs"].setdefault((parent, child), []).append(source)
        if source not in e["sources"]:
            e["sources"].append(source)
        e.setdefault("weights", {})[source] = weight
        if extra:
            if extra.get("level") is not None and e["ocr_level"] is None:
                e["ocr_level"] = extra["level"]

    for e in layout["edges"]:
        add("screenshot", e["parent"], e["child"], weight=1)
    for s in skills:
        for r in s.get("requires") or []:
            add("ocr", r["skill"], s["name"], weight=3, extra={"level": r.get("level")})
    prev = previous.get(tree_dir.name, {})
    prev_pos = {n["name"]: (n["col"], n["row"]) for n in prev.get("nodes", [])}
    for e in prev.get("edges", []):
        if e.get("parent") not in pos or e.get("child") not in pos:
            continue
        # the old edge counts as one "previous" vote plus its recorded sources (minimap, ...)
        entry = found.setdefault(frozenset((e["parent"], e["child"])),
                                 {"dirs": {}, "sources": [], "ocr_level": None})
        entry["dirs"].setdefault((e["parent"], e["child"]), []).append("previous")
        for src in e.get("sources", []):
            if src not in entry["sources"]:
                entry["sources"].append(src)
        if e.get("required_level") is not None and entry["ocr_level"] is None:
            entry["ocr_level"] = e["required_level"]

    edges = []
    for pair, e in found.items():
        dirs = e["dirs"]
        conflict = len(dirs) > 1
        ocr_dirs = [(d, v) for d, v in dirs.items() if "ocr" in v]
        if ocr_dirs:
            parent, child = ocr_dirs[0][0]                     # OCR names the prerequisite explicitly
        else:
            # prefer the new screenshot reading, then the carried-over direction
            def rank(d):
                return ("screenshot" in dirs[d], "previous" in dirs[d], len(dirs[d]))
            parent, child = max(dirs, key=rank)
        (pc, pr), (cc, cr) = pos[parent], pos[child]
        route = "straight" if (pc == cc or pr == cr) else "elbow"
        n_src = len(e["sources"])
        status = "confirmed" if (n_src >= 2 and not conflict) else "unverified"
        edges.append({"parent": parent, "child": child, "required_level": e["ocr_level"],
                      "sources": sorted(e["sources"]), "status": status, "route": route,
                      "direction_conflict": conflict})
    edges.sort(key=lambda x: (pos[x["parent"]][1], pos[x["parent"]][0],
                              pos[x["child"]][1], pos[x["child"]][0]))
    skill_names = [s["name"] for s in skills]
    node_names = set(pos)
    return {"nodes": [{"name": n["name"], "col": n["col"], "row": n["row"],
                       "how": n.get("how"), "score": n.get("score")} for n in layout["nodes"]],
            "edges": edges,
            "unplaced": [n for n in skill_names if n not in node_names],
            "extras": sorted(n for n in node_names if n not in set(skill_names)),
            "screenshots": layout.get("screenshots", 1)}


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "toram_captures")
    prev_path = Path(sys.argv[2] if len(sys.argv) > 2 else "skill_layouts_previous.json")
    out = Path(sys.argv[3] if len(sys.argv) > 3 else "skill_layouts.json")
    previous = json.loads(prev_path.read_text(encoding="utf-8")) if prev_path.exists() else {}
    result = {}
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        t = merge_tree(d, previous)
        if t:
            result[d.name] = t
            c = sum(e["status"] == "confirmed" for e in t["edges"])
            print(f"{d.name:22} nodes={len(t['nodes']):2} links={len(t['edges']):2} "
                  f"confirmed={c:2} unverified={len(t['edges']) - c:2} "
                  f"unplaced={t['unplaced']} extras={t['extras']}")
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
