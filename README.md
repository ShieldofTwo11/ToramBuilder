# Toram Build Studio 0.3.0 — desktop preview

A local-first Windows desktop application and static website for planning and saving Toram Online builds. Both versions share the same exported game data and offline build-share format.

## Desktop and website

- **Windows desktop:** full personal build manager plus skill/tree maintenance, game-data update import, and release-data export. Python is not required when using the installer.
- **Website:** personal builds saved in the visitor's browser, graphical read-only skill trees, manual skill/stat allocation, and offline share codes. The public game catalogue cannot be edited from the webpage.
- **Website sharing:** Open share code, Copy share code, and JSON import/export. Local short-ID controls remain desktop-only.
- **Publishing:** `web/` is a static site suitable for GitHub Pages. See **[GITHUB_PAGES_PUBLISHING.md](GITHUB_PAGES_PUBLISHING.md)** for deployment and routine game updates.
- **Release build:** run `build_release.bat` to create a static-site archive and the current Windows app installer in `dist/release/`.

## What's new in 0.3.0

- **Matching website and Windows releases.** The static web planner stores personal builds locally in the browser while keeping game data read-only. A desktop-maintained snapshot feeds both versions. PyInstaller and Inno Setup produce a per-user Windows installer that needs no Python installation.

- **Skill positions rebuilt from the screenshots.** Each skill is now identified by the tooltip captured with it (name label read by OCR above the selected circle, Skill Info button below), replacing the unreliable icon matching. Misplaced skills were corrected, every previously unplaced skill now has a spot, and Phalanx's staggered half-columns are preserved.
- **Browse without a build.** The Skill Planner works as a viewer from the start; levels and point totals activate once you select or create a build.
- **Maintain skills and trees in the app.** Add / Edit / Delete dialogs cover name, tree, MP cost, passive flag, weapons, description, grid position and incoming prerequisite links. **Add skill tree** creates a new tree together with its first skill. Edit mode lets you drag skill circles to a new grid cell (they snap to the grid) and **draw or remove prerequisite lines**: Shift+click one skill and then another to connect them (the app asks for the required level), click a line to delete it, and lines follow skills when they move — so a tree can be arranged to look like the in-game one.
- **Build IDs and completely offline sharing.** Every build has a stable short ID for local lookup. **Copy share code** creates a self-contained `TBS1…` code carrying the build's skill levels, manual stat allocations, point totals, character details and notes. Another player selects **Open share code…**, pastes it, and opens the build without an account, server or internet connection. JSON export/import is also available from the File menu.
- **The skill tree list follows your build.** Trees with invested skill points appear at the top (most invested first) and reorder automatically when you swap builds.
- **Readable descriptions.** OCR capture artifacts are cleaned out of skill descriptions (at import and by a one-time pass over the existing database), so they read like the in-game tooltips.
- **Catalogue and layout updates flow in automatically.** When `data/skills_source.json` or `data/skill_layouts.json` change (a new capture, e.g. a skill the catalogue missed), the database picks up the new rows on the next launch — existing builds and edits are kept.

## Current features

- Imports the captured skill catalogue (412 captured skills across 27 skill trees in this archive).
- Search skills by name, tree, or description.
- Browse captured weapon information, MP cost, passive marker, and OCR descriptions.
- Graphical skill tree per tree: skills on the in-game grid with prerequisite connectors; every connector marked **confirmed** (solid; at least two independent sources agree) or **unverified** (dashed; only one source saw it).
- Allocate skill levels from 0–10 (− / + pills, Shift-click = 5). The current project rule is 1 SP per skill level.
- Enter each character's available skill points and stat points; no maximum is assumed.
- Allocate stat points across STR, INT, VIT, AGI, DEX, and CRT.
- Create, edit, save, and delete multiple builds. Changes are saved locally as you work.
- Prerequisite problems are warnings and never block experimenting.
- Uses neutral text labels rather than Toram's original skill icons or artwork.

## Important data limitations

- Skill-tree layouts (`data/skill_layouts.json`, mirrored into the database) are reconstructed from the tree screenshots: each skill shot is recognised by its Skill Info button and its name label is read by OCR. Links marked *unverified* have only one supporting source and may be wrong; they are drawn dashed.
- A tree may contain a skill whose info page was never captured; its position is kept (from the tree screenshot OCR) but the skill stays invisible in the app until you add it with **＋ Add skill** using exactly the name shown on the tree (currently: Magic → *Magic: Laser*).
- Prerequisite levels: where OCR read a level it is used, otherwise the project rule (Lv5) is assumed. A skill counts as unlocked if any one of its incoming links is satisfied (it is not yet known whether the game ever needs several parents). Warnings only; nothing is enforced.
- The skill catalogue comes from the capture archive; OCR text can contain errors. The skill detail view preserves uncertainty rather than presenting every field as guaranteed, and the Edit dialog lets you correct any field.
- The captured screenshots are used only to reconstruct positions and links; none of their artwork ships with or appears in the application.
- No maximum skill-point or stat-point total is built into the app. Each build stores the values entered by its player.
- Automated build and equipment recommendation is deliberately outside the current version's scope. Skill levels and stats are allocated manually; shared codes preserve those choices exactly.

## Requirements

- Windows 10/11
- Python 3.10 or newer
- Internet access only to install PySide6 the first time

## Run from source

1. Install Python if needed.
2. Extract the project folder somewhere writable.
3. Open Command Prompt in the project folder.
4. Run:

   ```bat
   py -m pip install -r requirements.txt
   py app.py
   ```

Or double-click `launch.bat` after installing the requirement.

## Local save location

Builds and the imported skill catalogue are stored in a SQLite database at:

`%APPDATA%\ToramBuildStudio\toram_builds.sqlite3`

The database is created automatically on first launch. The original captured catalogue is bundled in `data/skills_source.json`.

## Share a build offline

1. Select a build and open **Overview & notes**.
2. Use **Copy share code** and send the copied `TBS1…` text to another player.
3. On their PC, select **Open share code…**, choose **Paste from clipboard**, then **Open shared build**.

The code contains a complete build snapshot: skill levels referenced by tree and name, manual stat
allocations, available points, character/build names, status and notes. It is compressed, versioned
and checksummed; it is not encrypted and does not synchronize later edits. The recipient needs a
compatible skill catalogue. If a skill cannot be found, the app reports it and imports everything
that can be matched.

**Copy ID** copies only the short local identifier. **Open build ID…** can open that build when it
is already present in the same PC's database; a short ID alone cannot retrieve another PC's data.

For a file instead of copy/paste, use **File → Export build to file…** and **File → Import build
from file…**. Re-importing a snapshot with an existing ID asks before replacing that local build.

## Tests

Run:

```bat
py -m pip install pytest
py -m pytest
```

## Planned next milestones

1. Whole-database backup and restore (individual build export/import is already available).
2. Stat formulas, equipment model, and validation rules as verified data becomes available.
3. A future recommendation/theorycrafting engine, developed separately from the current build manager.

## Project status

This is an early, functional data-and-build-management prototype, not a finished release. Toram Online is a third-party game; this project is an independent fan-made utility and is not affiliated with or endorsed by the game publisher.


## Rebuilding the tree layouts (optional)

`tools/` holds the scripts that produced `data/skill_layouts.json`. They need your `toram_captures/` folder (not included here) plus `pip install opencv-python numpy scipy pillow pytesseract` and the Tesseract program:

```bat
cd tools
py toram_layout.py path\to\toram_captures
py toram_minimap.py path\to\toram_captures
py rebuild_skill_layouts.py path\to\toram_captures path\to\previous_skill_layouts.json ..\data\skill_layouts.json
```

`toram_layout.py` classifies each screenshot as a base pan or a skill shot (by the Skill Info
button, blue or orange), stitches them into one map, names every selected circle by OCR of its
name label (order and icon matching as fallbacks) and writes per-tree `layout.json` plus a
`layout_check.png` for visual verification. `rebuild_skill_layouts.py` merges those positions
with the OCR "requires" text and the previously known link evidence into `data/skill_layouts.json`.

