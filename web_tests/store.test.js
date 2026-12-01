"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const Store = require("../web/js/store.js");

class MemoryStorage {
  constructor() { this.data = new Map(); }
  getItem(key) { return this.data.has(key) ? this.data.get(key) : null; }
  setItem(key, value) { this.data.set(key, String(value)); }
}

const CATALOGUE = {
  format: "toram-game-data",
  version: 1,
  data_version: "test-data",
  catalogue_fingerprint: "catalogue-sha",
  trees: [
    {
      key: "Assassin_Skill",
      name: "Assassin",
      skills: [
        { id: 10, skill_index: 1, name: "Assassin Stab" },
        { id: 11, skill_index: 2, name: "Sonic Blade" },
        { id: 12, skill_index: 3, name: "Arcane Strike" }
      ],
      nodes: [],
      links: [
        { parent: "Assassin Stab", child: "Sonic Blade", status: "confirmed", required_level: null },
        { parent: "Arcane Strike", child: "Sonic Blade", status: "unverified", required_level: 3 }
      ]
    },
    {
      key: "Magic_Skill",
      name: "Magic",
      skills: [{ id: 80, skill_index: 1, name: "Magic: Magic Cannon" }],
      nodes: [], links: []
    }
  ]
};

function makeStore(storage = new MemoryStorage()) {
  const ids = ["AAAAA-00000", "BBBBB-11111", "CCCCC-22222", "DDDDD-33333"];
  let tick = 0;
  const store = new Store.BuildStore(storage, {
    idGenerator: () => ids.shift() || "EEEEE-44444",
    now: () => `2026-01-02T03:04:${String(tick++).padStart(2, "0")}.000Z`
  });
  return { store, storage };
}

test("creates multiple persistent builds with internal 5-5 identities", () => {
  const { store, storage } = makeStore();
  const first = store.createBuild({ name: "First", available_skill_points: 60 });
  const second = store.createBuild({ name: "Second", character_name: "Alt" });
  assert.match(first.share_id, Store.SHARE_ID_PATTERN);
  assert.match(second.share_id, Store.SHARE_ID_PATTERN);
  assert.notEqual(first.share_id, second.share_id);
  assert.equal(first.id, first.share_id);
  assert.equal(store.listBuilds().length, 2);

  const reloaded = new Store.BuildStore(storage);
  assert.equal(reloaded.listBuilds().length, 2);
  assert.equal(reloaded.getBuild(first.id).name, "First");
  assert.equal(reloaded.getBuildByShareId(first.share_id.replace("-", "").toLowerCase()).id, first.id);
  assert.equal(reloaded.getBuild(first.id).available_skill_points, 60);
});

test("edits and deletes only local builds, clamps levels and calculates budgets", () => {
  const { store } = makeStore();
  const build = store.createBuild({ name: "Planner", available_skill_points: 10, available_stat_points: 20 });
  const skill = { tree_key: "Assassin_Skill", name: "Assassin Stab" };
  let changed = store.setSkillLevel(build.id, skill, 99);
  assert.equal(changed.skill_levels[Store.skillKey(skill.tree_key, skill.name)], 10);
  changed = store.setSkillLevel(build.id, skill, -2);
  assert.equal(Object.keys(changed.skill_levels).length, 0);
  store.setSkillLevel(build.id, skill, 10);
  changed = store.setSkillLevel(build.id, { tree_key: "Assassin_Skill", name: "Sonic Blade" }, 7);
  assert.deepEqual(Store.skillPointSummary(changed), { available: 10, spent: 17, remaining: -7, over_budget: 7 });

  changed = store.updateBuild(build.id, {
    name: "Updated",
    notes: "Keep this note",
    stat_allocations: { STR: 8, INT: 20, VIT: -10, AGI: 0, DEX: 2, CRT: 0 }
  });
  assert.equal(changed.name, "Updated");
  assert.equal(changed.notes, "Keep this note");
  assert.deepEqual(Store.statPointSummary(changed), { available: 20, spent: 30, remaining: -10, over_budget: 10 });
  assert.equal(store.deleteBuild(build.id), true);
  assert.equal(store.getBuild(build.id), null);
  assert.equal(store.deleteBuild(build.id), false);
});

test("exports the Storage.export_build payload shape with all stats and current catalogue IDs", () => {
  const { store } = makeStore();
  const build = store.createBuild({
    name: "Shared mage", character_name: "Test character", status: "Experimental",
    available_skill_points: 120, available_stat_points: 100, notes: "Portable notes"
  });
  store.updateBuild(build.id, { stat_allocations: { INT: 80, DEX: 20 } });
  store.setSkillLevel(build.id, { tree_key: "Magic_Skill", name: "Magic: Magic Cannon" }, 7);
  const payload = store.exportBuild(build.id, CATALOGUE, "2026-01-02T03:04:05+00:00");
  assert.equal(payload.format, "toram-build-share");
  assert.equal(payload.version, 1);
  assert.equal(payload.exported_at, "2026-01-02T03:04:05+00:00");
  assert.equal(payload.catalogue_fingerprint, "catalogue-sha");
  assert.equal(payload.share_id, build.share_id);
  assert.deepEqual(payload.build, {
    name: "Shared mage", character_name: "Test character", status: "Experimental",
    available_skill_points: 120, available_stat_points: 100,
    stat_allocations: { STR: 0, INT: 80, VIT: 0, AGI: 0, DEX: 20, CRT: 0 },
    notes: "Portable notes"
  });
  assert.deepEqual(payload.skills, [{ id: 80, tree_key: "Magic_Skill", skill_index: 1, name: "Magic: Magic Cannon", level: 7 }]);
});

test("import matches tree_key + name only, reports missing skills and preserves data", () => {
  const { store } = makeStore();
  const payload = {
    format: "toram-build-share", version: 1, share_id: "K7M2X-9Q4TD",
    catalogue_fingerprint: "different-catalogue",
    build: {
      name: "Imported", character_name: "Character", status: "Complete",
      available_skill_points: 120, available_stat_points: 100,
      stat_allocations: { STR: 0, INT: 80, VIT: 1, AGI: 0, DEX: 20, CRT: 2 }, notes: "Stats and notes survive"
    },
    skills: [
      { id: 999999, tree_key: "Assassin_Skill", skill_index: 999, name: "Assassin Stab", level: 8 },
      { id: 999998, tree_key: "Assassin_Skill", skill_index: 999, name: "Unknown skill", level: 10 }
    ]
  };
  const result = store.importBuild(payload, CATALOGUE);
  assert.equal(result.replaced, false);
  assert.deepEqual(result.missing_skills, ["Unknown skill"]);
  assert.equal(result.matched_by_fingerprint, false);
  const imported = store.getBuild(result.build_id);
  assert.equal(imported.share_id, "K7M2X-9Q4TD");
  assert.equal(imported.id, "K7M2X-9Q4TD");
  assert.equal(imported.skill_levels[Store.skillKey("Assassin_Skill", "Assassin Stab")], 8);
  assert.equal(Object.keys(imported.skill_levels).length, 1);
  assert.equal(imported.stat_allocations.INT, 80);
  assert.equal(imported.stat_allocations.DEX, 20);
  assert.equal(imported.notes, "Stats and notes survive");
});

test("same shared identity requires explicit replacement and never duplicates a build", () => {
  const { store } = makeStore();
  const payload = {
    format: "toram-build-share", version: 1, share_id: "K7M2X-9Q4TD",
    build: { name: "Original", stat_allocations: {} }, skills: []
  };
  const original = store.importBuild(payload, CATALOGUE);
  assert.throws(() => store.importBuild(payload, CATALOGUE), Store.ShareIdConflictError);
  assert.equal(store.listBuilds().length, 1);
  payload.build.name = "Replacement";
  payload.build.notes = "New snapshot";
  const replaced = store.importBuild(payload, CATALOGUE, { replaceExisting: true });
  assert.equal(replaced.replaced, true);
  assert.equal(replaced.build_id, original.build_id);
  assert.equal(store.listBuilds().length, 1);
  assert.equal(store.getBuild(original.build_id).name, "Replacement");
  assert.equal(store.getBuild(original.build_id).share_id, "K7M2X-9Q4TD");
});

test("prerequisites default to level 5, use alternate parents and emit one warning per skill", () => {
  const { store } = makeStore();
  const build = store.createBuild({ name: "Warnings" });
  store.setSkillLevel(build.id, { tree_key: "Assassin_Skill", name: "Sonic Blade" }, 1);
  let changed = store.getBuild(build.id);
  let warnings = Store.prerequisiteWarnings(CATALOGUE, changed);
  assert.equal(warnings.length, 1);
  assert.match(warnings[0].message, /Assassin Stab Lv5/);
  assert.match(warnings[0].message, /Arcane Strike Lv3/);

  store.setSkillLevel(build.id, { tree_key: "Assassin_Skill", name: "Arcane Strike" }, 3);
  changed = store.getBuild(build.id);
  warnings = Store.prerequisiteWarnings(CATALOGUE, changed);
  assert.equal(warnings.length, 0);
});

test("rejects malformed imports and malformed persisted envelopes", () => {
  const { store, storage } = makeStore();
  assert.throws(() => store.importBuild({ format: "other" }, CATALOGUE), /Not a Toram/);
  assert.throws(() => store.importBuild({ format: "toram-build-share", version: 99 }, CATALOGUE), /version/);
  assert.throws(() => store.importBuild({ format: "toram-build-share", version: 1, build: {}, skills: [null] }, CATALOGUE), /invalid skill entry/);
  storage.setItem(Store.STORAGE_KEY, "not-json");
  assert.throws(() => new Store.BuildStore(storage), /damaged/);
});
