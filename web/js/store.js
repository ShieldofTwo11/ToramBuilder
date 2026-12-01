/* Local build persistence and portable build conversion. No catalogue mutation APIs. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.ToramStore = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const STAT_NAMES = Object.freeze(["STR", "INT", "VIT", "AGI", "DEX", "CRT"]);
  const STATUSES = Object.freeze(["In Progress", "Experimental", "Complete"]);
  const SHARE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
  const SHARE_ID_PATTERN = /^[0-9A-HJKMNP-TV-Z]{5}-[0-9A-HJKMNP-TV-Z]{5}$/;
  const STORAGE_KEY = "toram-build-studio.web.builds.v1";

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function isObject(value) {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
  }

  function integer(value, fallback, maximum) {
    const number = Number(value);
    if (!Number.isFinite(number)) return fallback;
    return Math.min(maximum, Math.max(0, Math.trunc(number)));
  }

  function cleanText(value, fallback, maximum) {
    return String(value == null ? fallback : value).slice(0, maximum);
  }

  function clampSkillLevel(level) {
    return integer(level, 0, 10);
  }

  function skillKey(treeKey, name) {
    return String(treeKey) + "\u001f" + String(name);
  }

  function normalizeShareId(code) {
    const original = String(code || "").toUpperCase().trim();
    const cleaned = original.replace(/[^A-Z0-9]/g, "");
    return cleaned.length === 10 ? cleaned.slice(0, 5) + "-" + cleaned.slice(5) : original;
  }

  function randomShareId() {
    let values;
    if (typeof globalThis !== "undefined" && globalThis.crypto && globalThis.crypto.getRandomValues) {
      values = globalThis.crypto.getRandomValues(new Uint32Array(10));
    } else {
      values = Array.from({ length: 10 }, function () {
        return Math.floor(Math.random() * 0x100000000);
      });
    }
    let body = "";
    for (const value of values) body += SHARE_ALPHABET[value % SHARE_ALPHABET.length];
    return body.slice(0, 5) + "-" + body.slice(5);
  }

  function emptyStats() {
    return Object.fromEntries(STAT_NAMES.map(function (name) { return [name, 0]; }));
  }

  function normalizeLevels(raw) {
    const levels = {};
    if (!isObject(raw)) return levels;
    for (const [key, value] of Object.entries(raw)) {
      const level = clampSkillLevel(value);
      if (level > 0) levels[key] = level;
    }
    return levels;
  }

  function normalizeBuild(raw) {
    const source = isObject(raw) ? raw : {};
    const stats = emptyStats();
    const rawStats = isObject(source.stat_allocations) ? source.stat_allocations : {};
    for (const name of STAT_NAMES) stats[name] = integer(rawStats[name], 0, 9999);
    const shareId = normalizeShareId(source.share_id || source.id || randomShareId());
    return {
      id: String(source.id || shareId),
      share_id: shareId,
      name: cleanText(source.name, "Untitled build", 120) || "Untitled build",
      character_name: cleanText(source.character_name, "", 120),
      status: STATUSES.includes(source.status) ? source.status : "In Progress",
      available_skill_points: integer(source.available_skill_points, 0, 9999),
      available_stat_points: integer(source.available_stat_points, 0, 9999),
      skill_levels: normalizeLevels(source.skill_levels),
      stat_allocations: stats,
      notes: cleanText(source.notes, "", 50000),
      created_at: cleanText(source.created_at, new Date().toISOString(), 40),
      updated_at: cleanText(source.updated_at, new Date().toISOString(), 40)
    };
  }

  function skillPointSummary(build) {
    const available = integer(build && build.available_skill_points, 0, 9999);
    const spent = Object.values(build && build.skill_levels || {}).reduce(function (total, level) {
      return total + clampSkillLevel(level);
    }, 0);
    return { available, spent, remaining: available - spent, over_budget: Math.max(0, spent - available) };
  }

  function statPointSummary(build) {
    const available = integer(build && build.available_stat_points, 0, 9999);
    const allocations = build && build.stat_allocations || {};
    const spent = STAT_NAMES.reduce(function (total, name) {
      return total + integer(allocations[name], 0, 9999);
    }, 0);
    return { available, spent, remaining: available - spent, over_budget: Math.max(0, spent - available) };
  }

  function catalogueSkills(catalogue) {
    const skills = [];
    for (const tree of catalogue && Array.isArray(catalogue.trees) ? catalogue.trees : []) {
      for (const skill of Array.isArray(tree.skills) ? tree.skills : []) {
        skills.push(Object.assign({}, skill, { tree_key: tree.key }));
      }
    }
    return skills;
  }

  function prerequisiteWarnings(catalogue, build) {
    if (!build) return [];
    const levels = build.skill_levels || {};
    const warnings = [];
    for (const tree of catalogue && Array.isArray(catalogue.trees) ? catalogue.trees : []) {
      const names = new Map();
      for (const skill of tree.skills || []) names.set(skill.name, skillKey(tree.key, skill.name));
      const children = new Set((tree.links || []).map(function (link) { return link.child; }));
      for (const child of children) {
        const childKey = names.get(child);
        if (!childKey || clampSkillLevel(levels[childKey]) <= 0) continue;
        const incoming = (tree.links || []).filter(function (candidate) { return candidate.child === child; });
        // Each incoming link is an alternative unlock path, matching core/tree_layout.py.
        const unlocked = incoming.some(function (candidate) {
          const parentKey = names.get(candidate.parent);
          const needed = integer(candidate.required_level, 5, 10) || 5;
          return parentKey && clampSkillLevel(levels[parentKey]) >= needed;
        });
        if (unlocked) continue;
        const requirements = incoming.map(function (candidate) {
          const parentKey = names.get(candidate.parent);
          const needed = integer(candidate.required_level, 5, 10) || 5;
          const current = parentKey ? clampSkillLevel(levels[parentKey]) : 0;
          const status = candidate.status === "confirmed" ? "confirmed" : "unverified";
          return candidate.parent + " Lv" + needed + " (currently Lv" + current + "; " + status + ")";
        }).join(" or ");
        warnings.push({
          tree_key: tree.key,
          tree_name: tree.name,
          skill: child,
          message: tree.name + ": " + child + " is invested but needs " + requirements + "."
        });
      }
    }
    return warnings;
  }

  class ShareIdConflictError extends Error {
    constructor(existing) {
      super("A local build already uses this shared build identity.");
      this.name = "ShareIdConflictError";
      this.existing = clone(existing);
    }
  }

  class BuildStore {
    constructor(storage, options) {
      if (!storage || typeof storage.getItem !== "function" || typeof storage.setItem !== "function") {
        throw new Error("Browser storage is unavailable.");
      }
      this.storage = storage;
      this.key = options && options.key || STORAGE_KEY;
      this.idGenerator = options && options.idGenerator || randomShareId;
      this.now = options && options.now || function () { return new Date().toISOString(); };
      this.builds = this._read();
    }

    _read() {
      const text = this.storage.getItem(this.key);
      if (!text) return [];
      let parsed;
      try {
        parsed = JSON.parse(text);
      } catch (_error) {
        throw new Error("Saved browser build data is damaged. Export backups before clearing site data.");
      }
      if (!isObject(parsed) || parsed.format !== "toram-web-storage" || parsed.version !== 1 || !Array.isArray(parsed.builds)) {
        throw new Error("Saved browser build data has an unsupported format.");
      }
      return parsed.builds.map(normalizeBuild);
    }

    reload() {
      this.builds = this._read();
    }

    _commit(builds) {
      this.storage.setItem(this.key, JSON.stringify({ format: "toram-web-storage", version: 1, builds }));
      this.builds = builds;
    }

    _uniqueShareId() {
      for (let attempt = 0; attempt < 100; attempt += 1) {
        const candidate = normalizeShareId(this.idGenerator());
        if (SHARE_ID_PATTERN.test(candidate) && !this.builds.some(function (build) { return build.share_id === candidate; })) {
          return candidate;
        }
      }
      throw new Error("Could not allocate a unique internal build identity.");
    }

    listBuilds() {
      return clone(this.builds).sort(function (a, b) {
        return b.updated_at.localeCompare(a.updated_at) || a.name.localeCompare(b.name);
      });
    }

    getBuild(id) {
      const found = this.builds.find(function (build) { return build.id === String(id); });
      return found ? clone(found) : null;
    }

    getBuildByShareId(shareId) {
      const normalized = normalizeShareId(shareId);
      const found = this.builds.find(function (build) { return build.share_id === normalized; });
      return found ? clone(found) : null;
    }

    createBuild(input) {
      const shareId = this._uniqueShareId();
      const timestamp = this.now();
      const build = normalizeBuild(Object.assign({}, input || {}, {
        id: shareId,
        share_id: shareId,
        created_at: timestamp,
        updated_at: timestamp
      }));
      build.name = cleanText(input && input.name, "New build", 120).trim() || "New build";
      const next = this.builds.concat([build]);
      this._commit(next);
      return clone(build);
    }

    updateBuild(id, patch) {
      const index = this.builds.findIndex(function (build) { return build.id === String(id); });
      if (index < 0) throw new Error("That local build no longer exists.");
      const current = this.builds[index];
      const allowed = {};
      for (const field of ["name", "character_name", "status", "available_skill_points", "available_stat_points", "skill_levels", "stat_allocations", "notes"]) {
        if (Object.prototype.hasOwnProperty.call(patch || {}, field)) allowed[field] = patch[field];
      }
      const updated = normalizeBuild(Object.assign({}, current, allowed, {
        id: current.id,
        share_id: current.share_id,
        created_at: current.created_at,
        updated_at: this.now()
      }));
      if (!updated.name.trim()) updated.name = "Untitled build";
      const next = this.builds.slice();
      next[index] = updated;
      this._commit(next);
      return clone(updated);
    }

    setSkillLevel(id, skill, level) {
      const build = this.getBuild(id);
      if (!build) throw new Error("Select a local build before editing skill levels.");
      const key = skillKey(skill.tree_key, skill.name);
      const clamped = clampSkillLevel(level);
      if (clamped > 0) build.skill_levels[key] = clamped;
      else delete build.skill_levels[key];
      return this.updateBuild(id, { skill_levels: build.skill_levels });
    }

    deleteBuild(id) {
      const next = this.builds.filter(function (build) { return build.id !== String(id); });
      if (next.length === this.builds.length) return false;
      this._commit(next);
      return true;
    }

    exportBuild(id, catalogue, exportedAt) {
      const build = this.getBuild(id);
      if (!build) throw new Error("Select a local build before exporting.");
      const byKey = new Map();
      for (const skill of catalogueSkills(catalogue)) byKey.set(skillKey(skill.tree_key, skill.name), skill);
      const skills = [];
      for (const [key, rawLevel] of Object.entries(build.skill_levels)) {
        const skill = byKey.get(key);
        if (!skill) continue;
        skills.push({
          id: skill.id,
          tree_key: skill.tree_key,
          skill_index: skill.skill_index,
          name: skill.name,
          level: clampSkillLevel(rawLevel)
        });
      }
      skills.sort(function (a, b) {
        return a.tree_key.localeCompare(b.tree_key) || integer(a.skill_index, 0, 1000000) - integer(b.skill_index, 0, 1000000) || a.name.localeCompare(b.name);
      });
      const stats = emptyStats();
      for (const name of STAT_NAMES) stats[name] = integer(build.stat_allocations[name], 0, 9999);
      return {
        format: "toram-build-share",
        version: 1,
        exported_at: exportedAt || this.now().replace(/\.\d{3}Z$/, "+00:00"),
        catalogue_fingerprint: String(catalogue && (catalogue.catalogue_fingerprint || catalogue.data_version) || ""),
        share_id: build.share_id,
        build: {
          name: build.name,
          character_name: build.character_name,
          status: build.status,
          available_skill_points: build.available_skill_points,
          available_stat_points: build.available_stat_points,
          stat_allocations: stats,
          notes: build.notes
        },
        skills
      };
    }

    importBuild(data, catalogue, options) {
      if (!isObject(data) || data.format !== "toram-build-share") {
        throw new Error("Not a Toram Build Studio share file.");
      }
      if (integer(data.version, 0, 1000000) !== 1) throw new Error("Unsupported share file version.");
      const payload = data.build;
      const entries = data.skills;
      if (!isObject(payload) || !Array.isArray(entries) || !isObject(payload.stat_allocations || {})) {
        throw new Error("The share file has an invalid build structure.");
      }
      const suppliedId = normalizeShareId(data.share_id || "");
      const shareId = SHARE_ID_PATTERN.test(suppliedId) ? suppliedId : this._uniqueShareId();
      const existing = this.getBuildByShareId(shareId);
      if (existing && !(options && options.replaceExisting)) throw new ShareIdConflictError(existing);

      const byTreeAndName = new Map();
      for (const skill of catalogueSkills(catalogue)) byTreeAndName.set(skillKey(skill.tree_key, skill.name), skill);
      const levels = {};
      const missing = [];
      for (const entry of entries) {
        if (!isObject(entry)) throw new Error("The share file contains an invalid skill entry.");
        // Numeric IDs are deliberately ignored: they are local to a particular catalogue.
        const target = byTreeAndName.get(skillKey(entry.tree_key, entry.name));
        if (!target) {
          missing.push(cleanText(entry.name, "Unnamed skill", 300));
          continue;
        }
        const level = clampSkillLevel(entry.level);
        const key = skillKey(target.tree_key, target.name);
        if (level > 0) levels[key] = level;
        else delete levels[key];
      }
      const timestamp = this.now();
      const imported = normalizeBuild({
        id: existing ? existing.id : shareId,
        share_id: shareId,
        name: cleanText(payload.name, "Imported build", 120) || "Imported build",
        character_name: cleanText(payload.character_name, "", 120),
        status: payload.status,
        available_skill_points: payload.available_skill_points,
        available_stat_points: payload.available_stat_points,
        skill_levels: levels,
        stat_allocations: payload.stat_allocations,
        notes: cleanText(payload.notes, "", 50000),
        created_at: existing ? existing.created_at : timestamp,
        updated_at: timestamp
      });
      const next = this.builds.filter(function (build) { return !existing || build.id !== existing.id; });
      next.push(imported);
      this._commit(next);
      return {
        build_id: imported.id,
        replaced: Boolean(existing),
        missing_skills: missing,
        matched_by_fingerprint: false
      };
    }
  }

  return {
    STAT_NAMES,
    STATUSES,
    SHARE_ALPHABET,
    SHARE_ID_PATTERN,
    STORAGE_KEY,
    BuildStore,
    ShareIdConflictError,
    skillKey,
    normalizeShareId,
    randomShareId,
    clampSkillLevel,
    skillPointSummary,
    statPointSummary,
    prerequisiteWarnings,
    catalogueSkills
  };
});
