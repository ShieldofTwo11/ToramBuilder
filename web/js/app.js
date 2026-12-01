(function () {
  "use strict";

  const Share = window.ToramShare;
  const Store = window.ToramStore;
  const Tree = window.ToramTree;
  const $ = function (id) { return document.getElementById(id); };

  const state = {
    catalogue: null,
    store: null,
    persistent: true,
    build: null,
    selectedTreeKey: null,
    selectedSkillKey: null,
    shareCode: "",
    toastTimer: null
  };

  class MemoryStorage {
    constructor() { this.values = new Map(); }
    getItem(key) { return this.values.has(key) ? this.values.get(key) : null; }
    setItem(key, value) { this.values.set(key, String(value)); }
    removeItem(key) { this.values.delete(key); }
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function showToast(message, isError, duration) {
    const toast = $("toast");
    clearTimeout(state.toastTimer);
    toast.textContent = message;
    toast.classList.toggle("error", Boolean(isError));
    toast.hidden = false;
    state.toastTimer = setTimeout(function () { toast.hidden = true; }, duration || 4500);
  }

  function setSaved(message, isError) {
    const target = $("save-state");
    target.textContent = message;
    target.classList.toggle("error", Boolean(isError));
  }

  function markSaved() {
    setSaved(state.persistent ? "Saved locally" : "Session only", !state.persistent);
  }

  function showStorageError(error) {
    setSaved("Not saved", true);
    showToast(error && error.message ? error.message : "The build could not be saved in this browser.", true, 7000);
  }

  function closeDialog(dialog) {
    if (dialog && dialog.open) dialog.close();
  }

  function currentTree() {
    return state.catalogue && state.catalogue.trees.find(function (tree) { return tree.key === state.selectedTreeKey; }) || null;
  }

  function selectedSkill() {
    const tree = currentTree();
    if (!tree || !state.selectedSkillKey) return null;
    return tree.skills.find(function (skill) {
      return Store.skillKey(tree.key, skill.name) === state.selectedSkillKey;
    }) || null;
  }

  function levels() {
    return state.build ? state.build.skill_levels : {};
  }

  function treeSpent(tree) {
    return (tree.skills || []).reduce(function (total, skill) {
      return total + Store.clampSkillLevel(levels()[Store.skillKey(tree.key, skill.name)]);
    }, 0);
  }

  function sortedTreeGroups() {
    if (!state.catalogue) return { invested: [], other: [] };
    const invested = [];
    const other = [];
    for (const tree of state.catalogue.trees) (treeSpent(tree) > 0 ? invested : other).push(tree);
    const byName = function (a, b) { return a.name.localeCompare(b.name); };
    invested.sort(byName);
    other.sort(byName);
    return { invested, other };
  }

  function renderBuildList() {
    const list = $("build-list");
    list.replaceChildren();
    const builds = state.store ? state.store.listBuilds() : [];
    $("builds-empty").hidden = builds.length > 0;
    for (const build of builds) {
      const button = element("button", "build-list-item" + (state.build && state.build.id === build.id ? " selected" : ""));
      button.type = "button";
      button.setAttribute("aria-pressed", String(Boolean(state.build && state.build.id === build.id)));
      button.append(element("strong", "", build.name));
      const subtitle = (build.character_name ? build.character_name + " · " : "") + build.status;
      button.append(element("span", "", subtitle));
      button.addEventListener("click", function () { selectBuild(build.id); });
      list.append(button);
    }
  }

  function renderBuildForm() {
    const build = state.build;
    $("build-fields").disabled = !build;
    $("share-build-button").disabled = !build || !state.catalogue;
    $("export-json-button").disabled = !build || !state.catalogue;
    $("delete-build-button").disabled = !build;
    $("build-title").textContent = build ? build.name : "Catalogue browser";
    $("build-subtitle").textContent = build ? (build.character_name || "Build planning controls enabled") : "Select a build to enable planning controls.";
    const values = {
      "build-name": build ? build.name : "",
      "character-name": build ? build.character_name : "",
      "build-status": build ? build.status : "In Progress",
      "available-sp": build ? build.available_skill_points : 0,
      "available-stat": build ? build.available_stat_points : 0,
      "build-notes": build ? build.notes : ""
    };
    for (const [id, value] of Object.entries(values)) $(id).value = value;
    document.querySelectorAll("[data-stat]").forEach(function (input) {
      input.value = build ? build.stat_allocations[input.dataset.stat] : 0;
    });
    setSaved(build && state.persistent ? "Saved locally" : build ? "Session only" : "", false);
    renderDetails();
  }

  function renderSummary() {
    const spCard = $("sp-summary-card");
    const statCard = $("stat-summary-card");
    if (!state.build) {
      $("sp-summary").textContent = "—";
      $("sp-remaining").textContent = "Select a build";
      $("stat-summary").textContent = "—";
      $("stat-remaining").textContent = "Select a build";
      $("skill-count").textContent = "—";
      $("tree-count").textContent = "Across your build";
      $("stats-inline-summary").textContent = "";
      spCard.classList.remove("over-budget");
      statCard.classList.remove("over-budget");
      $("build-warnings").hidden = true;
      return;
    }
    const sp = Store.skillPointSummary(state.build);
    const stats = Store.statPointSummary(state.build);
    $("sp-summary").textContent = sp.spent + " / " + sp.available + " spent";
    $("sp-remaining").textContent = sp.over_budget ? sp.over_budget + " over budget" : sp.remaining + " remaining";
    $("stat-summary").textContent = stats.spent + " / " + stats.available + " spent";
    $("stat-remaining").textContent = stats.over_budget ? stats.over_budget + " over budget" : stats.remaining + " remaining";
    spCard.classList.toggle("over-budget", sp.over_budget > 0);
    statCard.classList.toggle("over-budget", stats.over_budget > 0);
    const investedSkills = Object.values(state.build.skill_levels).filter(function (level) { return Number(level) > 0; }).length;
    const investedTrees = state.catalogue ? state.catalogue.trees.filter(function (tree) { return treeSpent(tree) > 0; }).length : 0;
    $("skill-count").textContent = String(investedSkills);
    $("tree-count").textContent = investedTrees + (investedTrees === 1 ? " tree invested" : " trees invested");
    $("stats-inline-summary").textContent = "· " + stats.spent + " spent";
    renderWarnings(sp, stats);
  }

  function renderWarnings(sp, stats) {
    const box = $("build-warnings");
    box.replaceChildren();
    const prerequisites = Store.prerequisiteWarnings(state.catalogue, state.build);
    if (!sp.over_budget && !stats.over_budget && !prerequisites.length) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    box.append(element("strong", "", "Planning warnings — not blocking"));
    if (sp.over_budget) box.append(element("p", "", "Skill points are " + sp.over_budget + " over the available total."));
    if (stats.over_budget) box.append(element("p", "", "Stat points are " + stats.over_budget + " over the available total."));
    if (prerequisites.length) {
      const list = element("ul");
      prerequisites.slice(0, 6).forEach(function (warning) { list.append(element("li", "", warning.message)); });
      if (prerequisites.length > 6) list.append(element("li", "", "…and " + (prerequisites.length - 6) + " more prerequisite warnings."));
      box.append(list);
    }
  }

  function renderTreeOptions() {
    const select = $("tree-select");
    if (!state.catalogue) return;
    const groups = sortedTreeGroups();
    const all = groups.invested.concat(groups.other);
    if (!all.some(function (tree) { return tree.key === state.selectedTreeKey; })) {
      state.selectedTreeKey = all.length ? all[0].key : null;
    }
    select.replaceChildren();
    function addGroup(label, trees) {
      if (!trees.length) return;
      const group = element("optgroup");
      group.label = label;
      for (const tree of trees) {
        const option = element("option", "", tree.name + (treeSpent(tree) ? " · " + treeSpent(tree) + " SP" : ""));
        option.value = tree.key;
        option.selected = tree.key === state.selectedTreeKey;
        group.append(option);
      }
      select.append(group);
    }
    addGroup("Invested trees", groups.invested);
    addGroup(state.build ? "Other skill trees" : "All skill trees", groups.other);
    select.disabled = !all.length;
    select.value = state.selectedTreeKey || "";
  }

  function renderTree(force) {
    const tree = currentTree();
    if (!tree) {
      $("tree-caption").textContent = "No skill trees are available in this catalogue.";
      return;
    }
    if (force || !state.treeView.tree || state.treeView.tree.key !== tree.key) {
      state.treeView.setTree(tree, levels(), state.selectedSkillKey);
    } else {
      state.treeView.update(levels(), state.selectedSkillKey);
    }
    const unplaced = state.treeView.layout.unplaced.length;
    $("tree-caption").textContent = tree.skills.length + " skills · " + (tree.links || []).length + " links" + (unplaced ? " · " + unplaced + " automatically placed" : "") + ". Layout is read-only; select a node for details.";
  }

  function evidenceText(value) {
    return typeof value === "string" ? value : JSON.stringify(value);
  }

  function appendEvidence(container, title, entries) {
    container.append(element("h4", "", title));
    if (!Array.isArray(entries) || !entries.length) {
      container.append(element("p", "", "None captured."));
      return;
    }
    const list = element("ul");
    entries.forEach(function (entry) { list.append(element("li", "", evidenceText(entry))); });
    container.append(list);
  }

  function renderDetails() {
    const skill = selectedSkill();
    $("skill-detail-empty").hidden = Boolean(skill);
    $("skill-detail-content").hidden = !skill;
    if (!skill) return;
    const tree = currentTree();
    const key = Store.skillKey(tree.key, skill.name);
    const level = Store.clampSkillLevel(levels()[key]);
    $("detail-initials").textContent = Tree.initials(skill.name);
    $("detail-tree").textContent = tree.name;
    $("detail-name").textContent = skill.name;
    $("detail-type").textContent = skill.passive ? "Passive" : "Active / not marked passive";
    $("detail-mp").textContent = skill.mp_cost == null ? "Not captured" : String(skill.mp_cost);
    const weapons = Array.isArray(skill.weapons) ? skill.weapons.filter(Boolean) : [];
    $("detail-weapons").textContent = weapons.join(", ") || skill.weapon_text || "Not clear in capture";
    $("detail-description").textContent = skill.description || "No readable description was captured.";
    $("skill-level").value = String(level);
    $("skill-level").disabled = !state.build;
    $("level-minus").disabled = !state.build || level <= 0;
    $("level-plus").disabled = !state.build || level >= 10;
    $("level-edit-hint").textContent = state.build ? "1 SP per level. Changes save automatically." : "Select a local build to edit levels.";

    const prerequisites = $("detail-prereqs");
    prerequisites.replaceChildren();
    const incoming = (tree.links || []).filter(function (link) { return link.child === skill.name; });
    if (!incoming.length) {
      prerequisites.append(element("p", "", "No prerequisite links found (start of a chain)."));
    } else {
      const list = element("ul");
      incoming.forEach(function (link) {
        const needed = Tree.neededLevel(link);
        const parentLevel = Store.clampSkillLevel(levels()[Store.skillKey(tree.key, link.parent)]);
        const met = parentLevel >= needed;
        const item = element("li", "", link.parent + " at Lv" + needed + " · currently Lv" + parentLevel + " ");
        item.append(element("span", "prereq-status" + (met ? " met" : ""), (link.status === "confirmed" ? "confirmed" : "unverified") + " · " + (met ? "met" : "not met")));
        if (Array.isArray(link.sources) && link.sources.length) item.title = "Sources: " + link.sources.join(", ");
        list.append(item);
      });
      prerequisites.append(list);
    }

    const outgoing = (tree.links || []).filter(function (link) { return link.parent === skill.name; });
    $("leads-section").hidden = !outgoing.length;
    const leads = $("detail-leads");
    leads.replaceChildren();
    outgoing.forEach(function (link) {
      leads.append(element("li", "", link.child + " (" + (link.status === "confirmed" ? "confirmed" : "unverified") + ")"));
    });
    const notes = $("detail-source-notes");
    notes.replaceChildren();
    appendEvidence(notes, "Captured requirements", skill.captured_requirements);
    appendEvidence(notes, "Review notes", skill.review);
    $("source-details").open = false;
  }

  function refreshAfterAllocation() {
    renderBuildList();
    renderSummary();
    renderTreeOptions();
    renderTree(false);
    renderDetails();
    markSaved();
  }

  function selectBuild(id) {
    if (!state.store) return;
    state.build = id == null ? null : state.store.getBuild(id);
    renderBuildList();
    renderBuildForm();
    renderSummary();
    renderTreeOptions();
    renderTree(false);
    renderDetails();
  }

  function openNewBuildDialog() {
    const dialog = $("new-build-dialog");
    const form = $("new-build-form");
    form.reset();
    $("new-build-name").value = "New build";
    $("new-available-sp").value = "0";
    $("new-available-stat").value = "0";
    dialog.showModal();
    setTimeout(function () { $("new-build-name").focus(); $("new-build-name").select(); }, 0);
  }

  function setSelectedSkillLevel(rawLevel) {
    const skill = selectedSkill();
    if (!skill || !state.build) {
      showToast("Select a local build before editing skill levels.", true);
      return;
    }
    const tree = currentTree();
    const target = Object.assign({}, skill, { tree_key: tree.key });
    try {
      state.build = state.store.setSkillLevel(state.build.id, target, rawLevel);
      refreshAfterAllocation();
    } catch (error) {
      showStorageError(error);
    }
  }

  function exportPayload() {
    if (!state.build || !state.catalogue) throw new Error("Create or select a build first.");
    return state.store.exportBuild(state.build.id, state.catalogue);
  }

  async function copyText(text, fallbackArea) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (_error) {
        // Fall through to the visible text-area/manual selection fallback.
      }
    }
    if (fallbackArea) {
      fallbackArea.focus();
      fallbackArea.select();
      if (document.execCommand) {
        try {
          if (document.execCommand("copy")) return true;
        } catch (_error) {
          // Manual copy remains available in the selected visible text area.
        }
      }
    }
    return false;
  }

  async function openShareDialog(copyAutomatically) {
    if (!state.build) return;
    const dialog = $("share-dialog");
    state.shareCode = "";
    $("share-code-output").value = "";
    $("share-code-output").placeholder = "Generating share code…";
    $("copy-code-button").disabled = true;
    $("share-status").className = "dialog-status";
    $("share-status").textContent = "Generating a deterministic TBS1 share code…";
    dialog.showModal();
    try {
      const code = await Share.encodeShareCode(exportPayload());
      state.shareCode = code;
      $("share-code-output").value = code;
      $("share-code-output").placeholder = "";
      $("copy-code-button").disabled = false;
      $("share-status").textContent = code.length + " characters. Ready to copy.";
      if (copyAutomatically) await copyShareCode();
    } catch (error) {
      $("share-status").className = "dialog-status error";
      $("share-status").textContent = error.message || "Could not create a share code. JSON export is still available.";
    }
  }

  async function copyShareCode() {
    if (!state.shareCode) return;
    const copied = await copyText(state.shareCode, $("share-code-output"));
    $("share-status").className = "dialog-status " + (copied ? "success" : "");
    $("share-status").textContent = copied ? "Share code copied to the clipboard." : "Clipboard access is unavailable. The code is selected; press Ctrl+C or use your device’s copy command.";
    if (copied) showToast("Share code copied.");
  }

  function exportJson() {
    try {
      const payload = exportPayload();
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      const safeName = state.build.name.replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 50) || "build";
      anchor.href = url;
      anchor.download = "ToramBuild_" + safeName + ".toram.json";
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      showToast("JSON build file exported.");
    } catch (error) {
      showToast(error.message || "Could not export this build.", true);
    }
  }

  function openImportDialog() {
    if (!state.catalogue) {
      showToast("Wait for the skill catalogue to load before importing.", true);
      return;
    }
    $("share-code-input").value = "";
    $("import-status").textContent = "";
    $("import-status").className = "dialog-status";
    $("import-dialog").showModal();
    setTimeout(function () { $("share-code-input").focus(); }, 0);
  }

  function reportImport(result) {
    const build = state.store.getBuild(result.build_id);
    selectBuild(result.build_id);
    closeDialog($("import-dialog"));
    if (result.missing_skills.length) {
      const missing = result.missing_skills;
      const shown = missing.slice(0, 8).join(", ") + (missing.length > 8 ? "…" : "");
      showToast((result.replaced ? "Updated" : "Imported") + " “" + build.name + "”, but " + missing.length + " skill(s) could not be matched: " + shown + ". All other build data was imported.", true, 12000);
    } else {
      showToast((result.replaced ? "Updated" : "Imported") + " “" + build.name + "” with all skill levels and stats.", false, 6000);
    }
  }

  function importPayload(payload) {
    if (!state.catalogue) {
      showToast("Wait for the skill catalogue to load before importing.", true);
      return null;
    }
    try {
      const result = state.store.importBuild(payload, state.catalogue, { replaceExisting: false });
      reportImport(result);
      return result;
    } catch (error) {
      if (error instanceof Store.ShareIdConflictError) {
        const existing = error.existing;
        const replace = window.confirm("A local build named “" + existing.name + "” already belongs to this shared build. Replace it with the imported snapshot? This cannot be undone.");
        if (!replace) return null;
        try {
          const result = state.store.importBuild(payload, state.catalogue, { replaceExisting: true });
          reportImport(result);
          return result;
        } catch (replacementError) {
          showToast(replacementError.message || "Could not import this build.", true, 7000);
          return null;
        }
      }
      showToast(error.message || "Could not import this build.", true, 7000);
      return null;
    }
  }

  async function openCode() {
    const code = $("share-code-input").value;
    if (!code.trim()) {
      $("import-status").className = "dialog-status error";
      $("import-status").textContent = "Paste a share code first.";
      return;
    }
    $("open-code-button").disabled = true;
    $("import-status").className = "dialog-status";
    $("import-status").textContent = "Checking and decompressing the share code…";
    try {
      const payload = await Share.decodeShareCode(code);
      const result = importPayload(payload);
      if (result === null && !$("import-dialog").open) return;
      if (result === null) {
        $("import-status").textContent = "Import cancelled or incomplete.";
      }
    } catch (error) {
      $("import-status").className = "dialog-status error";
      $("import-status").textContent = error.message || "The share code could not be opened.";
    } finally {
      $("open-code-button").disabled = false;
    }
  }

  async function pasteCode() {
    if (!navigator.clipboard || !navigator.clipboard.readText) {
      $("share-code-input").focus();
      $("import-status").textContent = "Clipboard reading is unavailable. Paste manually into the text area.";
      return;
    }
    try {
      $("share-code-input").value = await navigator.clipboard.readText();
      $("import-status").className = "dialog-status success";
      $("import-status").textContent = "Clipboard pasted. You can now open the share code.";
    } catch (_error) {
      $("share-code-input").focus();
      $("import-status").className = "dialog-status";
      $("import-status").textContent = "Clipboard access was blocked. Paste manually into the text area.";
    }
  }

  async function importJsonFile(file) {
    if (!file) return;
    if (!state.catalogue) {
      showToast("Wait for the skill catalogue to load before importing.", true);
      return;
    }
    if (file.size > Share.MAX_JSON_BYTES) {
      showToast("That JSON build file is too large.", true);
      return;
    }
    try {
      const payload = JSON.parse(await file.text());
      if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw new Error("The share file does not contain a build object.");
      importPayload(payload);
    } catch (error) {
      showToast(error instanceof SyntaxError ? "The selected file is not valid JSON." : error.message || "Could not import the selected file.", true, 7000);
    } finally {
      $("import-file-input").value = "";
    }
  }

  function configureDownload() {
    $("download-button").addEventListener("click", function () {
      const configured = String(window.TORAM_CONFIG && window.TORAM_CONFIG.windowsDownloadUrl || "").trim();
      if (!configured) {
        showToast("The Windows download link is being configured. Please check back soon.", false, 6500);
        return;
      }
      try {
        const url = new URL(configured, window.location.href);
        if (url.protocol !== "https:" && url.protocol !== "http:") throw new Error("Unsupported download URL.");
        const anchor = document.createElement("a");
        anchor.href = url.href;
        anchor.target = "_blank";
        anchor.rel = "noopener noreferrer";
        document.body.append(anchor);
        anchor.click();
        anchor.remove();
      } catch (_error) {
        showToast("The Windows download link is being configured. Please check back soon.", true, 6500);
      }
    });
  }

  function bindEvents() {
    document.querySelectorAll(".new-build-trigger").forEach(function (button) { button.addEventListener("click", openNewBuildDialog); });
    document.querySelectorAll(".dialog-close").forEach(function (button) {
      button.addEventListener("click", function () { closeDialog(button.closest("dialog")); });
    });
    $("browse-button").addEventListener("click", function () { selectBuild(null); });
    $("new-build-form").addEventListener("submit", function (event) {
      event.preventDefault();
      try {
        const build = state.store.createBuild({
          name: $("new-build-name").value,
          character_name: $("new-character-name").value,
          available_skill_points: $("new-available-sp").value,
          available_stat_points: $("new-available-stat").value
        });
        closeDialog($("new-build-dialog"));
        selectBuild(build.id);
        showToast("Build created. Planning controls are ready.");
      } catch (error) {
        showStorageError(error);
      }
    });
    $("delete-build-button").addEventListener("click", function () {
      if (!state.build) return;
      if (!window.confirm("Delete “" + state.build.name + "” from this browser? Export JSON first if you need a backup. This cannot be undone.")) return;
      try {
        state.store.deleteBuild(state.build.id);
        const remaining = state.store.listBuilds();
        selectBuild(remaining.length ? remaining[0].id : null);
        showToast("Local build deleted.");
      } catch (error) {
        showStorageError(error);
      }
    });
    $("build-form").addEventListener("submit", function (event) { event.preventDefault(); });
    $("build-form").addEventListener("input", function (event) {
      if (!state.build || !event.target.dataset.field) return;
      const patch = {};
      patch[event.target.dataset.field] = event.target.value;
      try {
        state.build = state.store.updateBuild(state.build.id, patch);
        $("build-title").textContent = state.build.name;
        $("build-subtitle").textContent = state.build.character_name || "Build planning controls enabled";
        renderBuildList();
        renderSummary();
        markSaved();
      } catch (error) {
        showStorageError(error);
      }
    });
    $("build-form").addEventListener("input", function (event) {
      if (!state.build || !event.target.dataset.stat) return;
      const allocations = Object.assign({}, state.build.stat_allocations);
      allocations[event.target.dataset.stat] = event.target.value;
      try {
        state.build = state.store.updateBuild(state.build.id, { stat_allocations: allocations });
        renderSummary();
        markSaved();
      } catch (error) {
        showStorageError(error);
      }
    });
    $("tree-select").addEventListener("change", function (event) {
      state.selectedTreeKey = event.target.value;
      state.selectedSkillKey = null;
      renderTree(true);
      renderDetails();
    });
    $("zoom-in").addEventListener("click", function () { state.treeView.zoom(1.2); });
    $("zoom-out").addEventListener("click", function () { state.treeView.zoom(1 / 1.2); });
    $("zoom-fit").addEventListener("click", function () { state.treeView.fit(); });
    $("level-minus").addEventListener("click", function () { setSelectedSkillLevel(Number($("skill-level").value) - 1); });
    $("level-plus").addEventListener("click", function () { setSelectedSkillLevel(Number($("skill-level").value) + 1); });
    $("skill-level").addEventListener("change", function () { setSelectedSkillLevel($("skill-level").value); });
    $("share-build-button").addEventListener("click", function () { openShareDialog(true); });
    $("copy-code-button").addEventListener("click", copyShareCode);
    $("export-json-button").addEventListener("click", exportJson);
    $("share-export-json-button").addEventListener("click", exportJson);
    $("import-code-button").addEventListener("click", openImportDialog);
    $("open-code-button").addEventListener("click", openCode);
    $("paste-code-button").addEventListener("click", pasteCode);
    $("import-json-button").addEventListener("click", function () {
      $("import-file-input").value = "";
      $("import-file-input").click();
    });
    $("import-file-input").addEventListener("change", function (event) { importJsonFile(event.target.files[0]); });
    configureDownload();
  }

  function validateCatalogue(data) {
    if (!data || data.format !== "toram-game-data" || Number(data.version) !== 1 || !Array.isArray(data.trees)) {
      throw new Error("The generated game catalogue has an unsupported format.");
    }
    for (const tree of data.trees) {
      if (!tree || typeof tree.key !== "string" || typeof tree.name !== "string" || !Array.isArray(tree.skills)) {
        throw new Error("The generated game catalogue contains an invalid skill tree.");
      }
      tree.nodes = Array.isArray(tree.nodes) ? tree.nodes : [];
      tree.links = Array.isArray(tree.links) ? tree.links : [];
      tree.skills = tree.skills.map(function (skill) { return Object.assign({}, skill, { tree_key: tree.key }); });
    }
    return data;
  }

  async function loadCatalogue() {
    try {
      const response = await fetch("data/game_data.json", { cache: "no-cache" });
      if (!response.ok) throw new Error("The generated game catalogue could not be loaded (HTTP " + response.status + ").");
      state.catalogue = validateCatalogue(await response.json());
      $("loading-banner").hidden = true;
      $("catalogue-version").textContent = state.catalogue.data_version ? "Catalogue " + state.catalogue.data_version : "Generated catalogue";
      $("footer-data-version").textContent = (state.catalogue.data_version ? "Catalogue " + state.catalogue.data_version : "Generated catalogue") + " · no game artwork";
      renderBuildForm();
      renderSummary();
      renderTreeOptions();
      renderTree(true);
      renderDetails();
    } catch (error) {
      $("loading-banner").classList.add("error");
      $("loading-banner").textContent = error.message + " Serve this folder over HTTP and make sure web/data/game_data.json has been generated.";
      $("tree-select").replaceChildren(element("option", "", "Catalogue unavailable"));
      $("tree-select").disabled = true;
      $("tree-caption").textContent = "The read-only catalogue is unavailable. Your local builds have not been changed.";
    }
  }

  function initialize() {
    state.treeView = new Tree.SkillTreeView($("tree-canvas"), {
      onSelect: function (key) {
        state.selectedSkillKey = key;
        state.treeView.update(levels(), key);
        renderDetails();
      },
      onZoom: function (percent) { $("zoom-label").textContent = percent + "%"; }
    });
    try {
      state.store = new Store.BuildStore(window.localStorage);
    } catch (error) {
      state.persistent = false;
      state.store = new Store.BuildStore(new MemoryStorage());
      showToast("Browser storage is unavailable or damaged. Builds will last for this session only. " + error.message, true, 10000);
    }
    bindEvents();
    const builds = state.store.listBuilds();
    selectBuild(builds.length ? builds[0].id : null);
    loadCatalogue();
    if (typeof ResizeObserver === "function") {
      let previousWidth = 0;
      const observer = new ResizeObserver(function (entries) {
        const width = entries[0].contentRect.width;
        if (previousWidth && Math.abs(width - previousWidth) > 20) state.treeView.fit();
        previousWidth = width;
      });
      observer.observe($("tree-canvas"));
    }
  }

  initialize();
})();
