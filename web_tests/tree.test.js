"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const Tree = require("../web/js/tree.js");

test("neutral initials follow the desktop convention", () => {
  assert.equal(Tree.initials("Assassin Stab"), "AS");
  assert.equal(Tree.initials("Magic: Magic Cannon"), "MM");
  assert.equal(Tree.initials("Dash"), "Da");
  assert.equal(Tree.initials(""), "?");
});

test("layout retains floating-point coordinates and automatically places missing nodes", () => {
  const tree = {
    skills: [{ name: "Placed" }, { name: "Missing A" }, { name: "Missing B" }],
    nodes: [{ name: "Placed", col: 1.5, row: 2.5 }]
  };
  const layout = Tree.layoutTree(tree);
  assert.equal(layout.positions.size, 3);
  assert.equal(layout.positions.get("Placed").column, 1.5);
  assert.equal(layout.positions.get("Placed").row, 2.5);
  assert.deepEqual(layout.unplaced, ["Missing A", "Missing B"]);
  assert.equal(layout.positions.get("Missing A").unplaced, true);
});

test("straight, elbow and midpoint links preserve read-only routes", () => {
  const layout = Tree.layoutTree({
    skills: [{ name: "Parent" }, { name: "Child" }],
    nodes: [{ name: "Parent", col: 1, row: 1 }, { name: "Child", col: 3, row: 4 }]
  });
  const straight = Tree.linkPoints({ parent: "Parent", child: "Child", route: "straight" }, layout.positions);
  const elbow = Tree.linkPoints({ parent: "Parent", child: "Child", route: "elbow" }, layout.positions);
  const mid = Tree.linkPoints({ parent: "Parent", child: "Child", route: "mid" }, layout.positions);
  assert.equal(straight.length, 2);
  assert.equal(elbow.length, 3);
  assert.equal(mid.length, 4);
  assert.equal(mid[1].x, (layout.positions.get("Parent").x + layout.positions.get("Child").x) / 2);
  assert.match(Tree.pathData(mid), /^M[\d.]+ [\d.]+ L/);
});

test("missing prerequisite levels default to 5", () => {
  assert.equal(Tree.neededLevel({ required_level: null }), 5);
  assert.equal(Tree.neededLevel({}), 5);
  assert.equal(Tree.neededLevel({ required_level: 3 }), 3);
});
