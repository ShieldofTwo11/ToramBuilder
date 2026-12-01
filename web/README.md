# Toram Build Studio static website

A dependency-free HTML/CSS/vanilla JavaScript build planner. The generated game catalogue is **read-only**; visitors can only edit their own browser-local builds.

## Local preview

From the project root, run:

```sh
python -m http.server 8000 --directory web
```

Then open <http://localhost:8000/>. No install or build step is required. Use an HTTP server rather than opening `index.html` through `file://`, because browsers normally block the catalogue `fetch` on local files.

For hosting, publish the contents of `web/` as the static site document root. Ordinary HTTPS static hosting is sufficient; there is no server-side application, framework, CDN, or external runtime dependency.

## GitHub Pages deployment

The repository's `.github/workflows/pages.yml` deploys this directory to GitHub Pages whenever a change to `web/` reaches `main`. The public site is <https://shieldoftwo11.github.io/ToramBuilder/>. The Windows button uses the repository's latest full GitHub Release; upload `ToramBuildStudio_Windows_Download.zip` as the release asset with that exact filename.

## Generated game data

`data/game_data.json` is generated from the project's catalogue and layout data. **Do not edit it by hand**: regenerate it with the project tooling so skill IDs, tree/name identities, links, source notes, and catalogue versions remain consistent. The website only reads this file and never adds, edits, moves, links, or deletes catalogue content.

## Local builds and transfer

- Multiple builds are saved automatically in browser `localStorage`. Build names, character names, status, available points, six stat allocations, notes, and skill levels are editable.
- Skill levels are 0–10 and cost 1 SP per level. Point overruns and unmet prerequisites are warnings, not blocks.
- Trees with investment are listed first. The catalogue remains browsable with no build selected, but level controls stay disabled.
- Clearing browser site data deletes local builds. Export important builds as JSON backups; localStorage does not synchronize between browsers or devices.
- **Copy share code** creates a `TBS1` code compatible with `core/sharing.py`. **Open share code…** accepts wrapped whitespace. Codes need a modern browser with `CompressionStream`, `DecompressionStream`, and Web Crypto (available on HTTPS and localhost). JSON import/export remains available when those APIs or clipboard access are unavailable.
- Share codes are portable and checksummed, not encrypted. Visible text areas provide copy/paste fallbacks.
- Imports match skills by `tree_key + name`, never by catalogue-local numeric IDs. Missing skills are reported while the remaining build data is preserved. Re-importing the same shared snapshot asks before replacement.
- Internal `share_id` values stay in stored and exported payloads for replacement identity. The website intentionally does **not** provide the desktop-only **Open build ID** or **Copy ID** features, short-ID lookup, or short-ID copy controls.

## Windows download setting

Set the release URL in `config.js`:

```js
window.TORAM_CONFIG.windowsDownloadUrl = "https://example.invalid/ToramBuildStudio-setup.exe";
```

Replace the example with the actual HTTPS release URL. When the setting is blank, the button explains that the download link is being configured instead of opening a broken URL.

## Automated checks

From the project root, with Node.js 22 or newer:

```sh
node --test web_tests/*.test.js
```

The browser-free tests cover canonical JSON, zlib/SHA-256 share-code framing, a hard-coded Python-generated Unicode vector, JavaScript-to-Python decoding when Python is available, local persistence, budgets, tree/name imports, replacement confirmation prerequisites in the store API, missing skills, layout helpers, static accessibility wiring, and site size. The static UI test also guards against adding the desktop-only short-ID controls.
