# Changelog

## 0.3.0
- Added a static website version with personal browser-saved builds and read-only game data. The
  website supports manual skill/stat allocation, graphical trees, portable share codes and JSON
  import/export; local short-ID controls remain desktop-only.
- Added matching game-data export for website/desktop releases and guarded desktop update imports
  with automatic SQLite backups. Added a PyInstaller + Inno Setup release pipeline producing a
  GitHub Pages site archive and a per-user Windows installer download; no Python is required by users.
- Skill positions rebuilt from the tree screenshots: each skill is identified by the tooltip
  captured together with it (name label OCR above the selected circle, Skill Info button below),
  so placements no longer rely on icon matching. Several misplaced skills corrected (e.g. the
  Assassin Stab / Secret Assassin swap), previously unplaced skills now placed, and Phalanx's
  half-column stagger is preserved instead of being rounded onto whole cells.
- New skills missing from the catalogue are detected from the tree screenshots (e.g. Magic: Laser)
  and captured tool updates now flow into the local database automatically (fingerprint-checked
  incremental import for both the skill catalogue and the tree layouts).
- Skill trees and skills can be browsed without creating a build (view-only planner; levels and
  points activate once a build is selected).
- Skill maintenance in the app: Add / Edit / Delete dialogs (name, tree, MP, passive, weapons,
  description, grid position, incoming prerequisite links), plus an edit mode that lets you drag
  skill circles to a new grid cell. **Add skill tree** creates a brand-new tree together with its
  first skill. Renaming a skill keeps its links; deleting one removes its position, links and
  invested levels.
- **Prerequisite lines are editable in edit mode**: Shift+click one skill and then another to draw
  a connector (with the required level), click a line to remove it, and lines follow skills when
  they are dragged. This makes arranging a tree to look like the in-game layout straightforward.
- **Build IDs and offline sharing**: every new or existing build receives a stable short ID for
  local lookup. The Overview tab can copy that ID or generate a self-contained, compressed and
  checksummed `TBS1…` share code carrying skill levels, manual stat allocations, point totals,
  character details and notes. **Open share code…** provides explicit Paste and Open buttons, and
  the File menu supports JSON export/import. Re-importing an existing ID asks before replacement;
  unmatched skills are reported. The experimental build recommender was removed from the current
  release scope and retained only in the pre-removal project archive.
- **Skill tree list follows the active build**: trees with skill points invested appear at the
  top (most invested first) and reorder automatically when you swap builds - no more clicking
  through every tree to find the build's skills. The list also keeps a readable 220 px default
  width (210 px minimum) instead of being compressed by the graphical planner.
- **OCR'd descriptions are cleaned up**: stray capture artifacts ("a Shoot small...", "fa *Power",
  "C Ma Each time...", "Op len,") are removed at import and by a one-time pass over the existing
  database, so descriptions read like the in-game text.
- Layouts now live in the database (imported from data/skill_layouts.json, re-imported when the
  file changes) so in-app edits persist across restarts.
- Layout tooling: `tools/rebuild_skill_layouts.py` merges the corrected placements with the OCR
  "requires" text and the previously known link evidence; `tools/toram_layout.py` updated to the
  new button/OCR based naming.

## 0.2.1
- Mouse wheel now zooms the skill tree directly (was Ctrl+wheel); click-and-drag pans; Shift+wheel scrolls.

## 0.2.0
- Skill Planner right pane: graphical skill tree on the in-game grid with prerequisite connectors (replaces the card list).
- New `core/tree_layout.py` (GUI-free, reusable for the website): layout loading, connector geometry, unlock state, prerequisite warnings.
- New `data/skill_layouts.json` (27 trees) built from three independent sources; links marked confirmed/unverified.
- Detail panel shows what unlocks a skill / what it leads to, with source status. Level box added to the detail panel.
- Layout tooling: connector detection now handles branching (shared-trunk) trees and half-column spacing (Phalanx); minimap reader added.
- Tests for layout data and prerequisite logic.

## 0.1.0
- First desktop prototype: build manager, skill catalogue, stat allocation, local saving.
