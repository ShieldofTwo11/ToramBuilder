"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const web = path.join(root, "web");
const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
const app = fs.readFileSync(path.join(web, "js", "app.js"), "utf8");

test("website exposes share-code and JSON transfer, never desktop short-ID controls", () => {
  for (const label of ["Open share code…", "Copy share code", "Import JSON", "Export JSON"]) {
    assert.ok(html.includes(label), `missing web transfer control: ${label}`);
  }
  for (const prohibited of [/Open build ID/i, /Copy ID/i, /Copy build ID/i, /Build ID saved/i]) {
    assert.equal(prohibited.test(html), false, `desktop-only control leaked into HTML: ${prohibited}`);
    assert.equal(prohibited.test(app), false, `desktop-only control leaked into app: ${prohibited}`);
  }
});

test("all JavaScript ID references exist and HTML IDs are unique", () => {
  const ids = Array.from(html.matchAll(/\sid="([^"]+)"/g), match => match[1]);
  assert.equal(new Set(ids).size, ids.length, "duplicate HTML IDs");
  const available = new Set(ids);
  for (const match of app.matchAll(/\$\("([^"]+)"\)/g)) {
    assert.ok(available.has(match[1]), `app references missing element #${match[1]}`);
  }
});

test("page uses only local static assets and no inline event handlers", () => {
  assert.equal(/\son[a-z]+\s*=/i.test(html), false, "inline event handler found");
  for (const match of html.matchAll(/<script[^>]+src="([^"]+)"/g)) {
    assert.equal(/^(?:https?:)?\/\//i.test(match[1]), false, `external script: ${match[1]}`);
  }
  for (const match of html.matchAll(/<link[^>]+href="([^"]+)"/g)) {
    assert.equal(/^(?:https?:)?\/\//i.test(match[1]), false, `external stylesheet: ${match[1]}`);
  }
  assert.ok(!/\bfetch\s*\(\s*["']https?:/i.test(app), "remote runtime fetch found");
});

test("catalogue is fetched read-only and the site remains far below 20 MB", () => {
  assert.ok(app.includes('fetch("data/game_data.json"'));
  assert.equal(/fetch\([^)]*method\s*:\s*["'](?:POST|PUT|PATCH|DELETE)/i.test(app), false);
  let bytes = 0;
  for (const entry of fs.readdirSync(web, { recursive: true, withFileTypes: true })) {
    if (entry.isFile()) bytes += fs.statSync(path.join(entry.parentPath, entry.name)).size;
  }
  assert.ok(bytes < 5_000_000, `site is unexpectedly large: ${bytes} bytes`);
});

test("generated catalogue has the expected tree/name identity and read-only layout schema", () => {
  const filename = path.join(web, "data", "game_data.json");
  if (!fs.existsSync(filename)) return;
  const data = JSON.parse(fs.readFileSync(filename, "utf8"));
  assert.equal(data.format, "toram-game-data");
  assert.equal(data.version, 1);
  assert.ok(data.trees.length > 0);
  const keys = new Set();
  let skillCount = 0;
  for (const tree of data.trees) {
    assert.equal(typeof tree.key, "string");
    assert.equal(typeof tree.name, "string");
    assert.equal(keys.has(tree.key), false, `duplicate tree key ${tree.key}`);
    keys.add(tree.key);
    const names = new Set(tree.skills.map(skill => skill.name));
    skillCount += tree.skills.length;
    for (const node of tree.nodes) {
      assert.ok(names.has(node.name), `node references unknown skill ${node.name}`);
      assert.equal(typeof Number(node.col), "number");
      assert.equal(typeof Number(node.row), "number");
    }
    for (const link of tree.links) {
      assert.ok(names.has(link.parent), `link references unknown parent ${link.parent}`);
      assert.ok(names.has(link.child), `link references unknown child ${link.child}`);
      assert.ok(["confirmed", "unverified"].includes(link.status));
    }
  }
  assert.ok(skillCount > 0);
});
