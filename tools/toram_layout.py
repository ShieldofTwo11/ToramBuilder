"""
toram_layout.py - turn the F10 tree screenshots of each skill tree into a layout.

For every tree folder (<tree>/_tree/*.png plus the skill folders from toram_process.py) it:
  1. finds the skill circles in each screenshot,
  2. lines overlapping screenshots up (scrolling) and merges them into one map,
  3. names the circles: the capture pattern is one (or two) base screenshots followed by one
     screenshot per skill in skills.json order; in a skill shot the selected skill is centred,
     its name label sits just above the circle and a Skill Info button (blue, or orange while
     the skill is locked / mid-flash) sits directly below it. The button marks a skill shot,
     the circle above it is the selected skill and OCR of the name band confirms which skill
     it is. Shots are mapped to skills by that OCR first, then by order, and anything left
     over falls back to icon matching against the tooltip title icons.
  4. reads which circles are joined by lines, and which end is the parent,
  5. writes <tree>/layout.json and a check picture <tree>/layout_check.png.

Usage:  python toram_layout.py [captures_folder] [--only TreeName]
Needs:  pip install opencv-python numpy scipy pillow pytesseract (+ the tesseract binary)
"""
import difflib
import glob
import json
import re
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy.optimize import linear_sum_assignment

REF_W = 2560          # sizes below are for a 2560-wide screenshot and scale with the image
UNIT_X, UNIT_Y = 180, 90   # grid spacing of skill circles
NODE_R = (38, 56)
N = 48
_yy, _xx = np.mgrid[:N, :N]
CM = ((_xx - N / 2 + .5) ** 2 + (_yy - N / 2 + .5) ** 2) <= (N * 0.46) ** 2
OBSTRUCTIONS = [(0, 940, 960, 1080), (1630, 935, 2230, 1080)]  # "Skill Points Left" and "Reset" (x0,y0,x1,y1)
VIEW = (330, 215, 2235, 1075)  # where the tree is drawn


# ------------------------------------------------------------------ icons
def title_icon(path):
    im = np.array(Image.open(path).convert("RGB"))
    strip = im[28:118, 100:1100]
    cols = (strip.max(axis=2) > 30).sum(axis=0)
    xs = np.where(cols >= 8)[0]
    if len(xs) == 0:
        return None
    x0 = xs[0]
    return im[24:112, 100 + x0 - 2:100 + x0 + 70]


def load_skills(tree_dir):
    f = Path(tree_dir) / "skills.json"
    data = json.loads(f.read_text(encoding="utf-8"))["skills"]
    out = []
    for s in data:
        g = glob.glob(f"{tree_dir}/{s['index']:04d}*/p1.png")
        ic = title_icon(g[0]) if g else None
        out.append({"name": s["name"], "index": s["index"], "icon": ic, "requires": s.get("requires", [])})
    return out


# ------------------------------------------------------------------ descriptors
def _fg_crop(rgb):
    g = rgb.max(axis=2)
    ys, xs = np.where(g > 40)
    if len(ys) < 50:
        return None
    return rgb[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def hue_feat(rgb, template):
    if template:
        rgb = _fg_crop(rgb)
        if rgb is None:
            return None
    p = cv2.resize(rgb, (N, N), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(p, cv2.COLOR_RGB2HSV).astype(np.float32)
    h, s, v = hsv[..., 0] / 180., hsv[..., 1] / 255., hsv[..., 2] / 255.
    w = (s > 0.35) * (v > 0.4) * CM
    feats = []
    for gy in range(4):
        for gx in range(4):
            sl = (slice(gy * 12, gy * 12 + 12), slice(gx * 12, gx * 12 + 12))
            idx = (h[sl] * 8).astype(int) % 8
            feats += [w[sl][idx == b].sum() for b in range(8)] + [w[sl].sum() * 2]
    f = np.array(feats, np.float32)
    n = np.linalg.norm(f)
    return f / n if n > 0 else f


def shape_feat(rgb, template):
    if template:
        rgb = _fg_crop(rgb)
        if rgb is None:
            return None
    p = cv2.resize(rgb, (N, N), interpolation=cv2.INTER_AREA).astype(np.float32)
    v = p.max(axis=2)
    v = cv2.GaussianBlur(v - cv2.GaussianBlur(v, (0, 0), 6), (0, 0), 1.0)
    gx, gy = cv2.Sobel(v, cv2.CV_32F, 1, 0), cv2.Sobel(v, cv2.CV_32F, 0, 1)
    mag = np.hypot(gx, gy) * CM
    ang = (np.arctan2(gy, gx) % np.pi) / np.pi
    feats = []
    for cy in range(6):
        for cx in range(6):
            sl = (slice(cy * 8, cy * 8 + 8), slice(cx * 8, cx * 8 + 8))
            b = (ang[sl] * 8).astype(int) % 8
            feats += [mag[sl][b == k].sum() for k in range(8)]
    f = np.array(feats, np.float32)
    n = np.linalg.norm(f)
    return f / n if n > 0 else f


def descriptor(rgb, template=False):
    return hue_feat(rgb, template), shape_feat(rgb, template)


def similarity(a, b):
    if a is None or b is None or a[0] is None or b[0] is None:
        return 0.0
    return 0.5 * float(a[0] @ b[0]) + 0.5 * float(a[1] @ b[1])


# ------------------------------------------------------------------ nodes in one screenshot
def detect_nodes(path):
    bgr = cv2.imread(str(path))
    h, w = bgr.shape[:2]
    sc = w / REF_W
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    g = cv2.medianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), 5)
    c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, dp=1.2, minDist=int(70 * sc), param1=120, param2=42,
                         minRadius=int(NODE_R[0] * sc), maxRadius=int(NODE_R[1] * sc))
    out = []
    if c is None:
        return bgr, out, sc
    vx0, vy0, vx1, vy1 = [int(v * sc) for v in VIEW]
    obs = [[int(v * sc) for v in o] for o in OBSTRUCTIONS]
    for x, y, r in np.round(c[0]).astype(int):
        if not (vx0 < x < vx1 and vy0 < y < vy1):
            continue
        if any(o[0] <= x <= o[2] and o[1] <= y <= o[3] for o in obs):
            continue
        p = int(r * 0.80)
        if y - p < 0 or x - p < 0 or y + p > h or x + p > w:
            continue
        # clean = not clipped by the viewport edge or a UI panel, so its icon can be trusted
        clean = (vx0 + r < x < vx1 - r and vy0 + r < y < vy1 - r and
                 not any(x + r > o[0] and x - r < o[2] and y + r > o[1] and y - r < o[3] for o in obs))
        out.append({"x": int(x), "y": int(y), "r": int(r), "clean": bool(clean),
                    "desc": descriptor(rgb[y - p:y + p, x - p:x + p])})
    return bgr, out, sc


# ------------------------------------------------------------------ stitching
def register(a_nodes, b_nodes, sc):
    """Shift that moves screenshot B's coordinates into A's. Votes over pairs whose icons look the same."""
    votes = []
    for i, a in enumerate(a_nodes):
        for j, b in enumerate(b_nodes):
            if similarity(a["desc"], b["desc"]) >= 0.93:
                votes.append((a["x"] - b["x"], a["y"] - b["y"]))
    best, best_n = None, 0
    tol = 6 * sc
    for dx, dy in votes:
        grp = [v for v in votes if abs(v[0] - dx) <= tol and abs(v[1] - dy) <= tol]
        if len(grp) > best_n:
            best_n, best = len(grp), (float(np.mean([v[0] for v in grp])), float(np.mean([v[1] for v in grp])))
    return best, best_n


def stitch(shots):
    """shots: list of (bgr, nodes, sc). Returns global nodes and each shot's offset."""
    offsets = [(0.0, 0.0)]
    glob_nodes = []
    for n in shots[0][1]:
        glob_nodes.append({**n, "seen": [(0, n["x"], n["y"])]})
    placed = [0]
    pending = list(range(1, len(shots)))
    notes = []
    while pending:
        progress = False
        for k in list(pending):
            for p in placed:
                (shift, votes) = register(shots[p][1], shots[k][1], shots[0][2])
                if shift is None or votes < 2:
                    continue
                dx, dy = shift
                offsets_p = offsets[p]
                offsets_k = (offsets_p[0] + dx, offsets_p[1] + dy)
                offsets.append(offsets_k) if k == len(offsets) else offsets.insert(k, offsets_k)
                placed.append(k)
                pending.remove(k)
                progress = True
                break
        if not progress:
            for k in pending:
                notes.append(f"screenshot {k + 1} could not be lined up with the others")
                offsets.insert(k, None)
            break
    for k, (bgr, nodes, sc) in enumerate(shots):
        if k == 0 or offsets[k] is None:
            continue
        ox, oy = offsets[k]
        for n in nodes:
            gx, gy = n["x"] + ox, n["y"] + oy
            hit = next((g for g in glob_nodes if abs(g["x"] - gx) < 14 * sc and abs(g["y"] - gy) < 14 * sc), None)
            if hit is None:
                glob_nodes.append({**n, "x": gx, "y": gy, "seen": [(k, n["x"], n["y"])]})
            else:
                hit["seen"].append((k, n["x"], n["y"]))
                if n["clean"] and not hit["clean"]:
                    hit["desc"], hit["clean"] = n["desc"], True
    return glob_nodes, offsets, notes


# ------------------------------------------------------------------ naming
def name_nodes(nodes, skills):
    sk = [s for s in skills if s["icon"] is not None]
    TD = [descriptor(s["icon"], True) for s in sk]
    S = np.array([[similarity(n["desc"], t) for t in TD] for n in nodes]) if nodes and sk else np.zeros((0, 0))
    if S.size == 0:
        return {}, []
    ri, ci = linear_sum_assignment(-S)
    assigned = {}
    for i, j in zip(ri, ci):
        order = np.argsort(-S[i])
        assigned[i] = {"name": sk[j]["name"], "score": float(S[i, j]), "best": sk[order[0]]["name"],
                       "clean": nodes[i]["clean"]}
    unplaced = [sk[j]["name"] for j in range(len(sk)) if j not in set(ci)]
    return assigned, unplaced


# ------------------------------------------------------------------ selected skill in a shot
def find_tesseract():
    exe = shutil.which("tesseract")
    if exe:
        return exe
    for cand in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                 r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                 r"C:\Program Files\Tesseract-OCR\tesseract.bat"):
        if Path(cand).exists():
            return cand
    return None


_TESS = find_tesseract()


def find_skill_button(bgr, sc):
    """The Skill Info button of the selected skill: blue, or orange while the skill is locked
    (or mid-flash). Returns (x, y, w, h) or None."""
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(int)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    blue = (b > 110) & (b - r > 35) & (b - g > 35)
    orange = (r > 150) & (r - b > 60) & (g > 60) & (g < r - 30) & (b < 110)
    mask = (blue | orange).astype(np.uint8)
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    vx0, vy0, vx1, vy1 = [int(v * sc) for v in VIEW]
    obs = [[int(v * sc) for v in o] for o in OBSTRUCTIONS]
    best = None
    for x, y, w, h, area in stats[1:]:
        if not (100 * sc <= w <= 240 * sc and 30 * sc <= h <= 75 * sc):
            continue
        cx, cy = x + w / 2, y + h / 2
        if not (vx0 < cx < vx1 and vy0 < cy < vy1):
            continue
        if any(o[0] <= cx <= o[2] and o[1] <= cy <= o[3] for o in obs):
            continue
        if area / (w * h) > 0.5 and (best is None or area > best[4]):
            best = (x, y, w, h, area)
    return None if best is None else best[:4]


def find_selected_circle(nodes, btn, sc):
    """The circle just above the Skill Info button = the selected skill."""
    if btn is None:
        return None
    bx, by, bw, _ = btn
    bcx = bx + bw / 2
    rs = [n["r"] for n in nodes] or [int(47 * sc)]
    r_med = int(np.median(rs))
    best = None
    for n in nodes:
        if abs(n["x"] - bcx) > 70 * sc:
            continue
        d = by - n["y"]                       # distance from button top up to circle centre
        if not (0.3 * r_med < d < 2.9 * r_med):
            continue
        score = abs(n["x"] - bcx) / (70 * sc) + abs(d - 1.35 * r_med) / (1.6 * r_med)
        if best is None or score < best[0]:
            best = (score, n)
    return None if best is None else (best[1]["x"], best[1]["y"], best[1]["r"])


_NAME_NOISE = re.compile(r"^(?:[lI|]+)?Lv?\d*$|^Locked$|^l$", re.IGNORECASE)


def clean_name_text(text):
    out = []
    for tok in text.split():
        tok = tok.strip("|lI·.,")
        if not tok or _NAME_NOISE.fullmatch(tok):
            continue
        out.append(tok)
    return " ".join(out)


def ocr_selected_name(bgr, btn, sel, sc):
    """OCR the name label just above the selected circle. Returns the cleaned text or ''. """
    if btn is None or sel is None or _TESS is None:
        return ""
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = _TESS
    bx, by, bw, _ = btn
    cx, cy, r = sel
    top = int(cy - r)
    band = bgr[max(0, top - 100):max(1, top - 2), int(cx - 250 * sc):int(cx + 250 * sc)]
    if band.size == 0:
        return ""
    g = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(g, 170, 255, cv2.THRESH_BINARY_INV)
    th = cv2.resize(th, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    try:
        txt = pytesseract.image_to_string(th, config="--psm 6")
    except Exception:
        return ""
    return clean_name_text(txt)


def best_name_match(text, skills, cutoff=0.45):
    """Fuzzy-match OCR text to a skill name. Returns (name, score, runner_up_score) or (None, 0, 0)."""
    if not text:
        return None, 0.0, 0.0
    scored = sorted(((difflib.SequenceMatcher(None, text.lower(), s["name"].lower()).ratio(), s["name"])
                     for s in skills), reverse=True)
    if not scored or scored[0][0] < cutoff:
        return None, scored[0][0] if scored else 0.0, scored[1][0] if len(scored) > 1 else 0.0
    return scored[0][1], scored[0][0], scored[1][0] if len(scored) > 1 else 0.0


# ------------------------------------------------------------------ connections
def _sample(shots, offsets, gx, gy, sc):
    """Pixel (BGR) at global point, from the first screenshot that shows it cleanly."""
    for k, (bgr, _, _) in enumerate(shots):
        if offsets[k] is None:
            continue
        x, y = int(round(gx - offsets[k][0])), int(round(gy - offsets[k][1]))
        vx0, vy0, vx1, vy1 = [int(v * sc) for v in VIEW]
        if not (vx0 + 6 < x < vx1 - 6 and vy0 + 6 < y < vy1 - 6):
            continue
        if any(o[0] * sc <= x <= o[2] * sc and o[1] * sc <= y <= o[3] * sc for o in OBSTRUCTIONS):
            continue
        return bgr, x, y
    return None


def path_evidence(shots, offsets, pts, horizontal_flags, sc):
    """Fraction of sample points along the path that look like a thin line."""
    good = total = 0
    for (gx, gy), horiz in zip(pts, horizontal_flags):
        s = _sample(shots, offsets, gx, gy, sc)
        if s is None:
            continue
        bgr, x, y = s
        d = int(round(5 * sc))
        if horiz:
            c = bgr[y - 1:y + 2, x].astype(np.float32).mean(axis=0)
            a, b = bgr[y - d - 2, x].astype(np.float32), bgr[y + d + 2, x].astype(np.float32)
        else:
            c = bgr[y, x - 1:x + 2].astype(np.float32).mean(axis=0)
            a, b = bgr[y, x - d - 2].astype(np.float32), bgr[y, x + d + 2].astype(np.float32)
        lum = lambda v: float(v @ np.array([0.114, 0.587, 0.299]))
        chroma = lambda v: float(v.max() - v.min())
        ok = (lum(c) - max(lum(a), lum(b)) > 22) or (chroma(c) - max(chroma(a), chroma(b)) > 40)
        total += 1
        good += ok
    return (good / total if total >= 4 else 0.0), total


def route(p, q, vertical_first_at_p, step):
    """Points along an elbow route from p to q. Returns (points, is_horizontal flags)."""
    (px, py), (qx, qy) = p, q
    pts, flags = [], []
    if abs(px - qx) < 6 or abs(py - qy) < 6:
        n = int(max(abs(px - qx), abs(py - qy)) / step)
        for i in range(1, n):
            t = i / n
            pts.append((px + (qx - px) * t, py + (qy - py) * t))
            flags.append(abs(py - qy) < 6)
        return pts, flags
    corner = (px, qy) if vertical_first_at_p else (qx, py)
    for (a, b, horiz) in ((p, corner, not vertical_first_at_p), (corner, q, vertical_first_at_p)):
        n = int(max(abs(a[0] - b[0]), abs(a[1] - b[1])) / step)
        for i in range(1, n):
            t = i / n
            pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            flags.append(horiz)
    return pts, flags


def find_edges(nodes, shots, offsets, sc):
    edges = []
    step = 7 * sc
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = nodes[i], nodes[j]
            p, q = (a["x"], a["y"]), (b["x"], b["y"])
            if np.hypot(p[0] - q[0], p[1] - q[1]) > 5 * UNIT_X * sc:
                continue
            best = None
            options = [None] if (abs(p[0] - q[0]) < 6 or abs(p[1] - q[1]) < 6) else [True, False]
            for vf in options:
                pts, flags = route(p, q, bool(vf), step)
                # drop sample points that fall inside a circle (the line is hidden there)
                keep = [(pt, fl) for pt, fl in zip(pts, flags)
                        if all(np.hypot(pt[0] - n["x"], pt[1] - n["y"]) > n["r"] + 5 * sc for n in nodes)]
                if len(keep) < 5:
                    continue
                ev, tot = path_evidence(shots, offsets, [k[0] for k in keep], [k[1] for k in keep], sc)
                # another circle sitting on the route means the line belongs to a shorter hop
                blocked = any(k != i and k != j and _near_route(n, pts, 10 * sc) for k, n in enumerate(nodes))
                if best is None or ev > best[0]:
                    best = (ev, vf, tot, blocked)
            if best and best[0] >= 0.82 and not best[3]:
                ev, vf, tot, _ = best
                # vertical_first_at_p True means the vertical segment sits on a's column: a is the parent
                if vf is None:
                    parent, child = (i, j) if (p[0] < q[0] or (abs(p[0] - q[0]) < 6 and p[1] < q[1])) else (j, i)
                else:
                    parent, child = (i, j) if vf else (j, i)
                edges.append({"parent": parent, "child": child, "evidence": round(ev, 2)})
    return edges


def _near_route(n, pts, tol):
    return any(np.hypot(n["x"] - x, n["y"] - y) < tol for x, y in pts)


# ------------------------------------------------------------------ one tree
def process_tree(tree_dir, log=print):
    tree_dir = Path(tree_dir)
    shots_files = sorted((tree_dir / "_tree").glob("*.png"))
    if not shots_files:
        log(f"{tree_dir.name}: no tree screenshots")
        return None
    skills = load_skills(tree_dir)
    shots = [detect_nodes(f) for f in shots_files]
    sc = shots[0][2]

    # --- classify each screenshot: base pan vs skill shot (Skill Info button present)
    btns, sels, texts = [], [], []
    for bgr, nodes, s in shots:
        btn = find_skill_button(bgr, s)
        btns.append(btn)
        sel = find_selected_circle(nodes, btn, s)
        sels.append(sel)
        texts.append(ocr_selected_name(bgr, btn, sel, s) if btn else "")
    skill_shots = [k for k, b in enumerate(btns) if b is not None]
    if not skill_shots:
        log(f"{tree_dir.name}: no skill screenshots (no Skill Info button found)")
        return None

    # --- stitch every screenshot into one map
    nodes, offsets, notes = stitch(shots)

    # --- attach each skill shot's selected circle to a node of the merged map
    sel_node = {}
    for k in skill_shots:
        if offsets[k] is None or sels[k] is None:
            continue
        gx, gy = sels[k][0] + offsets[k][0], sels[k][1] + offsets[k][1]
        hit = min((i for i, n in enumerate(nodes)),
                  key=lambda i: np.hypot(nodes[i]["x"] - gx, nodes[i]["y"] - gy), default=None)
        if hit is not None and np.hypot(nodes[hit]["x"] - gx, nodes[hit]["y"] - gy) < 16 * sc:
            sel_node[k] = hit
        else:
            nodes.append({"x": gx, "y": gy, "r": sels[k][2], "clean": False, "desc": None,
                          "seen": [(k, int(sels[k][0]), int(sels[k][1]))]})
            sel_node[k] = len(nodes) - 1
            notes.append(f"screenshot {k + 1}: selected circle was not matched, added as new node")

    # --- map skill shots to skills: OCR of the name band first, order second, icons last
    assigned = {}          # node index -> {"name", "score", "how"}
    taken = set()          # skill names already claimed
    ocr_claims = []        # (score, shot, node, name)
    for k in skill_shots:
        if k not in sel_node or not texts[k]:
            continue
        name, score, second = best_name_match(texts[k], skills)
        if name is not None and (score >= 0.62 or score - second >= 0.08):
            ocr_claims.append((score, k, sel_node[k], name))
    # ties (e.g. sibling skills whose names OCR the same) go to the EARLIEST shot: the capture
    # pattern is one shot per skill in skills.json order
    for score, k, ni, name in sorted(ocr_claims, key=lambda t: (-t[0], t[1])):
        if name in taken or ni in assigned:
            if name in taken:
                notes.append(f"screenshot {k + 1}: OCR repeated {name} (duplicate shot of the same skill)")
            continue
        assigned[ni] = {"name": name, "score": round(score, 2), "how": "ocr"}
        taken.add(name)
    # remaining shots: weak-but-readable OCR (against the not-yet-taken skills) first; only shots
    # with no readable text at all fall back to blind order pairing. When there are MORE skill
    # shots than catalogue skills the tree has a skill the tooltip capture missed, so weak OCR
    # must not claim names (a shot of an uncatalogued skill would steal one) - those leftovers
    # are resolved by icon matching or recorded as unknown skills below.
    n_mapped = len([k for k in skill_shots if k in sel_node])
    extra_shots = n_mapped - len(skills)
    weak_cut = 0.75 if extra_shots > 0 else 0.45
    rest_shots = [k for k in skill_shots if k in sel_node and sel_node[k] not in assigned]
    unreadable = []
    for k in rest_shots:
        if not texts[k]:
            unreadable.append(k)
            continue
        rest_skills = [s for s in skills if s["name"] not in taken]
        name, score, second = best_name_match(texts[k], rest_skills, cutoff=weak_cut)
        if name is not None:
            assigned[sel_node[k]] = {"name": name, "score": round(score, 2), "how": "ocr-weak"}
            taken.add(name)
        elif extra_shots <= 0:
            notes.append(f"screenshot {k + 1}: OCR text {texts[k]!r} matches only already-placed skills "
                         f"(duplicate shot); ignored")
    if extra_shots <= 0:
        rest_skills = [s for s in skills if s["name"] not in taken]
        for k, s in zip(unreadable, rest_skills):
            assigned[sel_node[k]] = {"name": s["name"], "score": 1.0, "how": "order"}
            taken.add(s["name"])
        if len(unreadable) > len(rest_skills):
            notes.append(f"{len(unreadable) - len(rest_skills)} skill screenshot(s) more than remaining skills "
                         f"(duplicate captures); extra shots ignored")
    # leftover shots (the tree has skills the catalogue missed): icon match against the untaken
    # skills, otherwise record the skill under its OCR name so its position is not lost
    extras = []
    for k in [k for k in skill_shots if k in sel_node and sel_node[k] not in assigned]:
        ni = sel_node[k]
        untaken = [s for s in skills if s["name"] not in taken and s["icon"] is not None]
        TD = [(s["name"], descriptor(s["icon"], True)) for s in untaken]
        scored = sorted(((similarity(nodes[ni].get("desc"), td), nm) for nm, td in TD), reverse=True)
        if scored and scored[0][0] >= 0.60 and scored[0][0] - (scored[1][0] if len(scored) > 1 else 0.0) >= 0.05:
            assigned[ni] = {"name": scored[0][1], "score": round(scored[0][0], 2), "how": "icon"}
            taken.add(scored[0][1])
            notes.append(f"screenshot {k + 1}: matched {scored[0][1]} by icon ({scored[0][0]:.2f})")
        else:
            toks = [t for t in texts[k].split() if len(t) > 1]
            name = (" ".join(toks))[:40] if toks else f"Unknown skill {k + 1}"
            assigned[ni] = {"name": name, "score": round(scored[0][0], 2) if scored else 0.0, "how": "ocr-unknown"}
            taken.add(name)
            extras.append(name)
            notes.append(f"screenshot {k + 1}: skill not in the catalogue, recorded as {name!r} "
                         f"(add it in the app to show it)")
    # anything still unnamed: icon matching against the tooltip title icons
    unnamed = [i for i in range(len(nodes)) if i not in assigned]
    icon_names, unplaced = name_nodes([nodes[i] for i in unnamed], [s for s in skills if s["name"] not in taken])
    for local_i, a in icon_names.items():
        if a["score"] >= 0.45:
            assigned[unnamed[local_i]] = {"name": a["name"], "score": round(a["score"], 2), "how": "icon"}
            taken.add(a["name"])
    unplaced = sorted(set(unplaced + [s["name"] for s in skills if s["name"] not in taken]))

    # --- grid coordinates and edges from the named nodes
    keep = sorted(assigned)
    nodes_k = [nodes[i] for i in keep]
    labels = [assigned[i] for i in keep]
    edges = find_edges(nodes_k, shots, offsets, sc)
    x0 = min(n["x"] for n in nodes_k)
    y0 = min(n["y"] for n in nodes_k)
    out_nodes = []
    for n, a in zip(nodes_k, labels):
        # the in-game grid allows half-step offsets (e.g. Phalanx's staggered columns), so keep
        # halves instead of rounding everything onto whole cells
        col = round((n["x"] - x0) / (UNIT_X * sc) * 2) / 2
        row = round((n["y"] - y0) / (UNIT_Y * sc) * 2) / 2
        out_nodes.append({"name": a["name"], "col": int(col) if col == int(col) else col,
                          "row": int(row) if row == int(row) else row, "score": round(a["score"], 2),
                          "how": a["how"], "x": round(n["x"] - x0), "y": round(n["y"] - y0)})
    dup_cells = len(out_nodes) - len({(n["col"], n["row"]) for n in out_nodes})
    if dup_cells:
        notes.append(f"{dup_cells} grid cell(s) shared by 2+ skills - check layout_check.png")
    result = {"tree": tree_dir.name, "screenshots": len(shots_files), "nodes": out_nodes,
              "edges": [{"parent": labels[e["parent"]]["name"], "child": labels[e["child"]]["name"],
                         "evidence": e["evidence"]} for e in edges],
              "unplaced": unplaced, "notes": notes,
              "low_confidence": [n["name"] for n in out_nodes if n["score"] < 0.7]}
    (tree_dir / "layout.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    draw_check(tree_dir / "layout_check.png", out_nodes, result["edges"])
    log(f"{tree_dir.name}: {len(out_nodes)} placed, {len(result['unplaced'])} unplaced, "
        f"{len(edges)} links, {len(result['low_confidence'])} low-confidence"
        + (f", notes: {'; '.join(notes)}" if notes else ""))
    return result


def draw_check(path, nodes, edges):
    if not nodes:
        return
    by = {n["name"]: n for n in nodes}
    cw, ch = 150, 70
    import math
    W = int(math.ceil(max(n["col"] for n in nodes) + 1)) * cw + 40
    H = int(math.ceil(max(n["row"] for n in nodes) + 1)) * ch + 60
    img = np.full((H, W, 3), 24, np.uint8)
    pos = lambda n: (int(20 + n["col"] * cw + cw // 2), int(30 + n["row"] * ch + 12))
    for e in edges:
        a, b = by[e["parent"]], by[e["child"]]
        pa, pb = pos(a), pos(b)
        cv2.line(img, pa, (pa[0], pb[1]), (200, 160, 80), 2)
        cv2.line(img, (pa[0], pb[1]), pb, (200, 160, 80), 2)
        cv2.circle(img, pb, 6, (80, 200, 255), -1)  # child end
    for n in nodes:
        x, y = pos(n)
        col = (60, 200, 90) if n["score"] >= 0.7 else (40, 140, 240)
        cv2.circle(img, (x, y), 10, col, -1)
        cv2.putText(img, n["name"][:20], (x - 62, y + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (235, 235, 235), 1, cv2.LINE_AA)
    cv2.imwrite(str(path), img)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = Path(args[0] if args else "toram_captures")
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    if only:
        args = [a for a in args if a != only]
        root = Path(args[0]) if args else root
    results = {}
    for d in sorted(p for p in root.iterdir() if p.is_dir() and (p / "_tree").exists()):
        if only and d.name != only:
            continue
        r = process_tree(d)
        if r:
            results[d.name] = r
    (root / "all_layouts.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
