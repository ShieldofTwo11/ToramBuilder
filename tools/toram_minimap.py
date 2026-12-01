"""
toram_minimap.py - second, independent reading of each skill tree's connections.

The in-game tree screen draws a small flat-background "minimap" in its top-left corner with one dot per
skill and a thin line for every prerequisite link. It is much easier to read than the main view (the
grey lines between un-invested skills are almost invisible against the stone background there).

For each tree this finds the minimap dots, lines them up with the nodes in <tree>/layout.json
(from toram_layout.py), reads which dots are joined, and writes <tree>/minimap.json.

Usage:  python toram_minimap.py [captures_folder]
Needs:  pip install opencv-python numpy scipy
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage

from toram_layout import route

REF_W = 2560
MINI = (340, 225, 890, 930)          # minimap area in a 2560-wide screenshot (x0, y0, x1, y1)
STEP_X = 79.25                       # minimap pixels per tree column (2560-wide screenshot)
STEP_Y = 39.7                        # minimap pixels per tree row


def minimap_image(path):
    bgr = cv2.imread(str(path))
    sc = bgr.shape[1] / REF_W
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    d = g - cv2.GaussianBlur(g, (0, 0), 8 * sc)       # thin bright lines / dots stand out from the flat backdrop
    return d, sc


def find_dots(d, sc):
    x0, y0, x1, y1 = [int(v * sc) for v in MINI]
    lab, n = ndimage.label(d[y0:y1, x0:x1] > 45)
    dots = []
    for i in range(1, n + 1):
        yy, xx = np.where(lab == i)
        w, h = xx.max() - xx.min() + 1, yy.max() - yy.min() + 1
        if 30 <= len(yy) <= 140 and 6 * sc <= w <= 11 * sc and 6 * sc <= h <= 11 * sc:
            dots.append((float(xx.mean() + x0), float(yy.mean() + y0)))
    return dots


def line_evidence(d, pts, flags, sc):
    good = total = 0
    for (x, y), horiz in zip(pts, flags):
        xi, yi = int(round(x)), int(round(y))
        if not (2 <= yi < d.shape[0] - 2 and 2 <= xi < d.shape[1] - 2):
            continue
        r = max(2, int(round(3 * sc)))
        patch = d[yi - r:yi + r + 1, xi - r:xi + r + 1]
        total += 1
        good += patch.max() > 35
    return (good / total if total >= 3 else 0.0), total


def process_tree(tree_dir, log=print):
    tree_dir = Path(tree_dir)
    layout = json.loads((tree_dir / "layout.json").read_text(encoding="utf-8"))
    nodes = {(int(round(n["col"] * 2)), n["row"]): n["name"] for n in layout["nodes"]}   # columns in half-steps
    edges, seen_nodes, total_dots = {}, set(), 0
    for shot in sorted((tree_dir / "_tree").glob("*.png")):
        d, sc = minimap_image(shot)
        dots = find_dots(d, sc)
        if not dots:
            continue
        total_dots += len(dots)
        mx0 = min(p[0] for p in dots); my0 = min(p[1] for p in dots)
        grid = {(int(round((x - mx0) / (STEP_X * sc / 2))), int(round((y - my0) / (STEP_Y * sc)))): (x, y) for x, y in dots}
        # each screenshot's minimap may show only part of the tree: find the offset that lines the most dots up
        best = max(((dc, dr) for dc in range(-16, 17) for dr in range(-12, 13)),
                   key=lambda o: sum(((c + o[0], r + o[1]) in grid) for c, r in nodes))
        hits = [(c, r) for (c, r) in nodes if (c + best[0], r + best[1]) in grid]
        if len(hits) < 3:
            continue
        # every node's expected minimap position, from the grid origin fitted to the dots that were found
        ox = float(np.mean([grid[(c + best[0], r + best[1])][0] - (c + best[0]) * STEP_X * sc / 2 for c, r in hits]))
        oy = float(np.mean([grid[(c + best[0], r + best[1])][1] - (r + best[1]) * STEP_Y * sc for c, r in hits]))
        x_lo, y_lo, x_hi, y_hi = [int(v * sc) for v in MINI]
        matched = {}
        for (c, r), nm in nodes.items():
            px, py = ox + (c + best[0]) * STEP_X * sc / 2, oy + (r + best[1]) * STEP_Y * sc
            if x_lo - 5 <= px <= x_hi and y_lo - 5 <= py <= y_hi:
                matched[nm] = (px, py)
        seen_nodes |= set(matched)
        names = list(matched)
        step = 3 * sc
        ux = STEP_X * sc
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                p, q = matched[names[i]], matched[names[j]]
                if np.hypot(p[0] - q[0], p[1] - q[1]) > 5.2 * ux:
                    continue
                aligned = abs(p[0] - q[0]) < 4 * sc or abs(p[1] - q[1]) < 4 * sc
                options = [None] if aligned else [True, False]
                if not aligned and abs(abs(p[0] - q[0]) - ux) < 12 * sc:
                    options.append("mid")
                best_o = None
                for vf in options:
                    pts, flags = route(p, q, vf if vf == "mid" else bool(vf), step)
                    keep = [(pt, f) for pt, f in zip(pts, flags)
                            if all(np.hypot(pt[0] - m[0], pt[1] - m[1]) > 6 * sc for m in matched.values())]
                    if len(keep) < 5:
                        continue
                    ev, tot = line_evidence(d, [k[0] for k in keep], [k[1] for k in keep], sc)
                    blocked = any(k not in (names[i], names[j]) and
                                  any(np.hypot(m[0] - x, m[1] - y) < 5 * sc for x, y in pts) for k, m in matched.items())
                    if best_o is None or ev > best_o[0]:
                        best_o = (ev, vf, blocked)
                if best_o and best_o[0] >= 0.85 and not best_o[2]:
                    ev, vf, _ = best_o
                    if vf is None or vf == "mid":
                        par, chi = (names[i], names[j]) if (p[0] < q[0] - 4 * sc or (abs(p[0] - q[0]) < 4 * sc and p[1] < q[1])) else (names[j], names[i])
                    else:
                        par, chi = (names[i], names[j]) if vf else (names[j], names[i])
                    kind = "straight" if vf is None else ("mid" if vf == "mid" else "elbow")
                    edges.setdefault((par, chi), {"parent": par, "child": chi, "evidence": round(ev, 2), "route": kind})
    edges = list(edges.values())
    dots, matched, best = [0] * total_dots, seen_nodes, None
    out = {"tree": tree_dir.name, "dots": len(dots), "layout_nodes": len(nodes), "matched": len(matched),
           "edges": edges}
    (tree_dir / "minimap.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    log(f"{tree_dir.name}: dots={len(dots)} layout_nodes={len(nodes)} matched={len(matched)} edges={len(edges)}")
    return out


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "toram_captures")
    for d in sorted(p for p in root.iterdir() if p.is_dir() and (p / "layout.json").exists()):
        process_tree(d)


if __name__ == "__main__":
    main()
