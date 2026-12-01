/* Read-only SVG skill-tree renderer with neutral initials, pan and zoom. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.ToramTree = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const CELL_X = 160;
  const CELL_Y = 72;
  const PAD = 90;
  const RADIUS = 26;

  function svgElement(tag, attributes, text) {
    const element = document.createElementNS(SVG_NS, tag);
    for (const [name, value] of Object.entries(attributes || {})) element.setAttribute(name, String(value));
    if (text != null) element.textContent = text;
    return element;
  }

  function initials(name) {
    const words = String(name || "").replace(/[:\-]/g, " ").split(/\s+/).filter(Boolean);
    if (!words.length) return "?";
    if (words.length > 1) return (Array.from(words[0])[0] + Array.from(words[1])[0]).toUpperCase();
    const first = Array.from(words[0]).slice(0, 2).join("");
    return first.charAt(0).toUpperCase() + first.slice(1).toLowerCase();
  }

  function neededLevel(link) {
    const value = Number(link.required_level);
    return Number.isFinite(value) && value > 0 ? Math.trunc(value) : 5;
  }

  function layoutTree(tree) {
    const positions = new Map();
    const placedNames = new Set();
    let maxColumn = 0;
    let maxRow = 0;
    for (const node of tree.nodes || []) {
      const column = Number(node.col);
      const row = Number(node.row);
      if (!Number.isFinite(column) || !Number.isFinite(row)) continue;
      positions.set(node.name, { column, row, x: PAD + column * CELL_X, y: PAD + row * CELL_Y });
      placedNames.add(node.name);
      maxColumn = Math.max(maxColumn, column);
      maxRow = Math.max(maxRow, row);
    }
    const unplaced = (tree.skills || []).filter(function (skill) { return !placedNames.has(skill.name); });
    unplaced.forEach(function (skill, index) {
      const column = index % 4;
      const row = maxRow + 2 + Math.floor(index / 4) * 2;
      positions.set(skill.name, { column, row, x: PAD + column * CELL_X, y: PAD + row * CELL_Y, unplaced: true });
      maxColumn = Math.max(maxColumn, column);
      maxRow = Math.max(maxRow, row);
    });
    for (const position of positions.values()) {
      maxColumn = Math.max(maxColumn, position.column);
      maxRow = Math.max(maxRow, position.row);
    }
    return {
      positions,
      width: Math.max(480, PAD * 2 + maxColumn * CELL_X),
      height: Math.max(360, PAD * 2 + maxRow * CELL_Y),
      unplaced: unplaced.map(function (skill) { return skill.name; })
    };
  }

  function linkPoints(link, positions) {
    const parent = positions.get(link.parent);
    const child = positions.get(link.child);
    if (!parent || !child) return [];
    if (link.route === "mid" && parent.column !== child.column) {
      const middleX = (parent.x + child.x) / 2;
      return [{ x: parent.x, y: parent.y }, { x: middleX, y: parent.y }, { x: middleX, y: child.y }, { x: child.x, y: child.y }];
    }
    if (link.route === "elbow" && parent.column !== child.column && parent.row !== child.row) {
      return [{ x: parent.x, y: parent.y }, { x: parent.x, y: child.y }, { x: child.x, y: child.y }];
    }
    return [{ x: parent.x, y: parent.y }, { x: child.x, y: child.y }];
  }

  function pathData(points) {
    return points.map(function (point, index) {
      return (index ? "L" : "M") + point.x + " " + point.y;
    }).join(" ");
  }

  function wrappedName(name) {
    const words = String(name || "Unnamed skill").split(/\s+/);
    const lines = [""];
    for (const word of words) {
      const current = lines[lines.length - 1];
      if (current && (current + " " + word).length > 20 && lines.length < 2) lines.push(word);
      else lines[lines.length - 1] = current ? current + " " + word : word;
    }
    if (lines.length === 2 && lines[1].length > 23) lines[1] = lines[1].slice(0, 22) + "…";
    return lines;
  }

  class SkillTreeView {
    constructor(container, options) {
      this.container = container;
      this.onSelect = options && options.onSelect || function () {};
      this.onZoom = options && options.onZoom || function () {};
      this.tree = null;
      this.levels = {};
      this.selectedKey = null;
      this.scale = 1;
      this.x = 0;
      this.y = 0;
      this.nodeElements = new Map();
      this.linkElements = [];
      this._drag = null;
      this._buildSvg();
    }

    _buildSvg() {
      this.container.replaceChildren();
      this.svg = svgElement("svg", {
        class: "skill-svg",
        role: "group",
        "aria-label": "Read-only skill tree. Select a skill to view details and edit its build level."
      });
      this.viewport = svgElement("g", { class: "tree-viewport" });
      this.linkLayer = svgElement("g", { class: "link-layer", "aria-hidden": "true" });
      this.nodeLayer = svgElement("g", { class: "node-layer" });
      this.viewport.append(this.linkLayer, this.nodeLayer);
      this.svg.append(this.viewport);
      this.container.append(this.svg);

      this.svg.addEventListener("pointerdown", this._pointerDown.bind(this));
      this.svg.addEventListener("pointermove", this._pointerMove.bind(this));
      this.svg.addEventListener("pointerup", this._pointerUp.bind(this));
      this.svg.addEventListener("pointercancel", this._pointerUp.bind(this));
      this.svg.addEventListener("wheel", this._wheel.bind(this), { passive: false });
      this.svg.addEventListener("dblclick", (event) => {
        if (!event.target.closest(".skill-node")) this.fit();
      });
    }

    setTree(tree, levels, selectedKey) {
      this.tree = tree;
      this.levels = levels || {};
      this.selectedKey = selectedKey || null;
      this.layout = layoutTree(tree);
      this.nodeElements.clear();
      this.linkElements = [];
      this.linkLayer.replaceChildren();
      this.nodeLayer.replaceChildren();
      this._drawLinks();
      this._drawNodes();
      this.update(levels, selectedKey);
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(() => this.fit());
      else this.fit();
    }

    _drawLinks() {
      for (const link of this.tree.links || []) {
        const points = linkPoints(link, this.layout.positions);
        if (points.length < 2) continue;
        const status = link.status === "confirmed" ? "confirmed" : "unverified";
        const path = svgElement("path", {
          class: "skill-link " + status,
          d: pathData(points),
          "data-parent": link.parent,
          "data-child": link.child
        });
        const title = svgElement("title", {}, link.parent + " → " + link.child + " · requires Lv" + neededLevel(link) + " · " + status + (link.direction_conflict ? " · direction conflict" : ""));
        path.append(title);
        this.linkLayer.append(path);
        this.linkElements.push({ element: path, link });
      }
    }

    _drawNodes() {
      const skills = (this.tree.skills || []).slice().sort(function (a, b) {
        return Number(a.skill_index || 0) - Number(b.skill_index || 0) || String(a.name).localeCompare(String(b.name));
      });
      for (const skill of skills) {
        const position = this.layout.positions.get(skill.name);
        if (!position) continue;
        const key = this.tree.key + "\u001f" + skill.name;
        const group = svgElement("g", {
          class: "skill-node" + (skill.passive ? " passive" : " active"),
          transform: "translate(" + position.x + " " + position.y + ")",
          tabindex: "0",
          role: "button",
          "data-skill-key": key
        });
        const title = svgElement("title", {}, skill.name + " · select for details");
        const selectedRing = svgElement("circle", { class: "selected-ring", r: RADIUS + 6 });
        const circle = svgElement("circle", { class: "node-circle", r: RADIUS });
        const initialText = svgElement("text", { class: "node-initials", "text-anchor": "middle", "dominant-baseline": "central" }, initials(skill.name));
        const pill = svgElement("rect", { class: "level-pill", x: -35, y: -RADIUS - 26, width: 70, height: 20, rx: 9 });
        const levelText = svgElement("text", { class: "level-text", x: 0, y: -RADIUS - 12, "text-anchor": "middle" }, "0 / 10");
        const nameText = svgElement("text", { class: "node-name", "text-anchor": "middle", y: RADIUS + 17 });
        const lines = wrappedName(skill.name);
        lines.forEach(function (line, index) {
          nameText.append(svgElement("tspan", { x: 0, dy: index ? 13 : 0 }, line));
        });
        group.append(title, selectedRing, circle, initialText, pill, levelText, nameText);
        const select = (event) => {
          event.stopPropagation();
          this.onSelect(key);
        };
        group.addEventListener("click", select);
        group.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            select(event);
          }
        });
        this.nodeLayer.append(group);
        this.nodeElements.set(key, { group, levelText, title, skill, position });
      }
    }

    update(levels, selectedKey) {
      this.levels = levels || {};
      this.selectedKey = selectedKey || null;
      const levelForName = (name) => Number(this.levels[this.tree.key + "\u001f" + name] || 0);
      for (const item of this.linkElements) {
        const met = levelForName(item.link.parent) >= neededLevel(item.link);
        item.element.classList.toggle("met", met);
      }
      for (const [key, item] of this.nodeElements) {
        const level = Math.min(10, Math.max(0, Number(this.levels[key] || 0)));
        const incoming = (this.tree.links || []).filter(function (link) { return link.child === item.skill.name; });
        const locked = incoming.length > 0 && !incoming.some(function (link) {
          return levelForName(link.parent) >= neededLevel(link);
        });
        item.group.classList.toggle("invested", level > 0);
        item.group.classList.toggle("maximum", level >= 10);
        item.group.classList.toggle("locked", level > 0 && locked);
        item.group.classList.toggle("selected", key === this.selectedKey);
        item.levelText.textContent = level + " / 10";
        item.group.setAttribute("aria-label", item.skill.name + ", level " + level + " of 10. Select for details.");
        item.title.textContent = item.skill.name + " · level " + level + "/10 · select for details";
      }
    }

    _applyTransform() {
      this.viewport.setAttribute("transform", "translate(" + this.x + " " + this.y + ") scale(" + this.scale + ")");
      this.onZoom(Math.round(this.scale * 100));
    }

    fit() {
      if (!this.layout) return;
      const width = this.container.clientWidth || 700;
      const height = this.container.clientHeight || 500;
      this.scale = Math.max(0.2, Math.min(1.15, (width - 24) / this.layout.width, (height - 24) / this.layout.height));
      this.x = (width - this.layout.width * this.scale) / 2;
      this.y = (height - this.layout.height * this.scale) / 2;
      this._applyTransform();
    }

    zoom(factor, center) {
      if (!this.layout) return;
      const width = this.container.clientWidth || 700;
      const height = this.container.clientHeight || 500;
      const point = center || { x: width / 2, y: height / 2 };
      const worldX = (point.x - this.x) / this.scale;
      const worldY = (point.y - this.y) / this.scale;
      const next = Math.max(0.2, Math.min(2.5, this.scale * factor));
      this.x = point.x - worldX * next;
      this.y = point.y - worldY * next;
      this.scale = next;
      this._applyTransform();
    }

    _pointerDown(event) {
      if (event.button !== 0 || event.target.closest(".skill-node")) return;
      this._drag = { id: event.pointerId, startX: event.clientX, startY: event.clientY, x: this.x, y: this.y };
      this.svg.setPointerCapture(event.pointerId);
      this.svg.classList.add("panning");
    }

    _pointerMove(event) {
      if (!this._drag || this._drag.id !== event.pointerId) return;
      this.x = this._drag.x + event.clientX - this._drag.startX;
      this.y = this._drag.y + event.clientY - this._drag.startY;
      this._applyTransform();
    }

    _pointerUp(event) {
      if (!this._drag || this._drag.id !== event.pointerId) return;
      this._drag = null;
      this.svg.classList.remove("panning");
      if (this.svg.hasPointerCapture(event.pointerId)) this.svg.releasePointerCapture(event.pointerId);
    }

    _wheel(event) {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      const bounds = this.svg.getBoundingClientRect();
      this.zoom(event.deltaY < 0 ? 1.12 : 0.89, { x: event.clientX - bounds.left, y: event.clientY - bounds.top });
    }
  }

  return { SkillTreeView, initials, layoutTree, linkPoints, pathData, neededLevel, CELL_X, CELL_Y, PAD };
});
