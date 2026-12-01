# GitHub Pages publishing and game-update guide

This project uses two GitHub features:

- **GitHub Pages** hosts the static web planner directly from `web/` using the included GitHub Actions workflow.
- **GitHub Releases** hosts `ToramBuildStudio_Windows_Download.zip`, containing the current desktop installer and readme.

The website has no server database and no public game-data editor. Visitors' builds stay in their own browser's local storage. Desktop builds stay in that PC's SQLite database. Share codes and JSON files transfer builds between versions without an account.

## First-time computer setup

1. Install Python 3.10+ and enable **Add Python to PATH**.
2. Install Git: https://git-scm.com/download/win (or `winget install --id Git.Git`).
3. Install the project requirements in the project folder:
   ```bat
   py -m pip install -r requirements.txt pyinstaller pytest
   ```
4. Install Inno Setup 6:
   ```bat
   winget install --id JRSoftware.InnoSetup --exact
   ```
5. Configure Git once, using your GitHub name and email:
   ```bat
   git config --global user.name "Your Name"
   git config --global user.email "you@example.com"
   ```

## Build and test a release

From the project root:

```bat
py -m pytest
py tests\smoke_offscreen.py
build_release.bat
```

Generated files are in `dist\release`:

- `github_pages_site.zip` — optional local archive of the static site. The Actions workflow deploys `web/` directly, so this ZIP does not need to be uploaded to GitHub Pages.
- `ToramBuildStudioSetup.exe` — the current Windows desktop installer.
- `ToramBuildStudio_Windows_Download.zip` — the installer and readme, ready to attach to a GitHub Release.
- `BUILD_INFO.json` — release versions, sizes and SHA-256 hashes.

The installer needs no Python and installs per-user without administrator rights. It is not code-signed, so Windows may show an unsigned-app warning.

## Preview the website locally

```bat
py -m http.server 8765 --directory web
```

Open http://localhost:8765 and test creating a build, allocating levels/stats, reloading, and copying/opening a share code. Stop the server with Ctrl+C. Do not preview through `file://`; the catalogue must be fetched through HTTP or HTTPS.

## Create the GitHub repository

1. Sign in to GitHub and choose **New repository**.
2. Name it, for example, `toram-build-studio`.
3. Choose **Public** for the simplest free GitHub Pages setup. Pages availability for private repositories depends on your GitHub plan.
4. Do not initialize it with a README, license or `.gitignore` when importing this existing project.
5. Create the repository and copy its HTTPS URL.

In Command Prompt, from the project root:

```bat
git init
git add .
git commit -m "Initial Toram Build Studio release"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPOSITORY.git
git push -u origin main
```

Replace `YOUR_USERNAME` and `YOUR_REPOSITORY` with the real values. GitHub may ask you to sign in through Git Credential Manager. `dist/`, `build/`, caches and SQLite databases are ignored; the Windows binary is distributed through Releases rather than committed to source control.

## Enable GitHub Pages

The repository includes `.github/workflows/pages.yml`.

1. Push the repository, then open its **Actions** tab and allow/inspect the **Deploy Toram Build Studio to GitHub Pages** workflow if GitHub prompts you.
2. Open **Settings → Pages**.
3. Under **Build and deployment → Source**, select **GitHub Actions** (not "Deploy from a branch").
4. Wait for the Pages workflow to finish successfully.
5. Open the published URL shown under Pages. It is normally:
   `https://YOUR_USERNAME.github.io/YOUR_REPOSITORY/`

The workflow runs on pushes to `main` that change `web/**` or the workflow itself. It can also be run manually from **Actions → Deploy Toram Build Studio to GitHub Pages → Run workflow**.

## Publish the Windows installer and connect the download button

1. Open the repository's **Releases** page.
2. Choose **Draft a new release**.
3. Create a tag such as `v0.3.0`, targeting `main`.
4. Enter a title such as `Toram Build Studio 0.3.0` and add release notes.
5. Attach `dist\release\ToramBuildStudio_Windows_Download.zip` as a release asset.
6. Publish it as a full release, not a draft or prerelease.
7. Open `web\config.js` and set `windowsDownloadUrl` to:
   ```text
   https://github.com/YOUR_USERNAME/YOUR_REPOSITORY/releases/latest/download/ToramBuildStudio_Windows_Download.zip
   ```
   Example structure:
   ```js
   window.TORAM_CONFIG = {
     windowsDownloadUrl: "https://github.com/YOUR_USERNAME/YOUR_REPOSITORY/releases/latest/download/ToramBuildStudio_Windows_Download.zip"
   };
   ```
8. Commit and push the configuration:
   ```bat
   git add web\config.js
   git commit -m "Connect Windows release download"
   git push
   ```

`releases/latest/download/...` always points to the asset with that filename in the latest full release. Future releases therefore do **not** require another config edit as long as the asset keeps the same name.

## Test the live site

In a normal window and a private/incognito window:

- Load the catalogue and graphical trees.
- Create a build and allocate skills/stats.
- Reload and verify that the build remains.
- Copy a share code and open it in the other browser/profile.
- Test JSON export/import.
- Click **Download for Windows** and confirm that the Release ZIP downloads.
- Install that downloaded copy and verify the expected catalogue.

Website sharing intentionally has **Open share code** and **Copy share code**, not the desktop-only local-ID buttons. Game data is read-only on the website.

## Routine game-data update

1. Open the desktop app and add/correct skills, trees, positions, descriptions, weapons, MP or prerequisite links.
2. Select **Game data → Export website & release data…**.
3. Enter a new data version and select the **ToramBuildStudio project folder**.
4. The exporter updates generated files in:
   - `web\data\game_data.json`;
   - `data\skills_source.json`;
   - `data\skill_layouts.json`;
   - `release_info.json`.
5. Run tests and `build_release.bat`.
6. Review and commit the changes:
   ```bat
   git status
   git add .
   git commit -m "Update game data to YYYY.MM.DD"
   git push
   ```
7. GitHub Actions redeploys the website automatically when `web/` changed.
8. Create a new GitHub Release with a new tag, attach the new `ToramBuildStudio_Windows_Download.zip`, and publish it as the latest full release.

There is no need to edit `web/config.js` for routine releases when using the stable `releases/latest/download/` URL.

## Updating an installed desktop app

Distribute the new installer, or provide the smaller `game_data.json` update:

1. In the installed app, select **Game data → Import game data update…**.
2. Select the new file and read the overwrite warning.
3. Continue only if replacing supplied catalogue fields/layouts is intended. The app automatically backs up the database under `%APPDATA%\ToramBuildStudio\backups`.
4. Personal builds and invested levels are preserved; skills absent from a partial update are not deleted.

On the public site, the current file is available at `data/game_data.json` relative to the Pages URL, for example:
`https://YOUR_USERNAME.github.io/YOUR_REPOSITORY/data/game_data.json`.

## Optional custom domain

1. Open **Repository → Settings → Pages → Custom domain** and enter the domain.
2. Configure the DNS records GitHub requests at your DNS provider.
3. Wait for DNS checks, then enable **Enforce HTTPS** when available.
4. Follow GitHub's official Pages custom-domain documentation for the exact records for your domain type.

Keep using the default `github.io` address until the custom domain works. Browser-local builds are origin-specific, so changing the public origin can make old browser builds unavailable; export/share them before switching.

## Data safety and troubleshooting

- Website builds live only in that browser's local storage; clearing site data, private browsing or changing origin can make them unavailable. Use share codes or JSON exports as backups.
- A normal Pages redeploy at the same URL does not clear local storage.
- Desktop builds remain in `%APPDATA%\ToramBuildStudio\toram_builds.sqlite3`.
- Share codes are snapshots, encoded rather than encrypted, and do not synchronize later edits.
- If the download button says it is not configured, check `web/config.js` for the correct owner/repository and publish a full Release containing the exact ZIP filename.
- If Pages shows a 404, confirm the Actions workflow succeeded and **Settings → Pages → Source** is **GitHub Actions**.
- If new data does not appear, confirm you exported into the project root, committed `web/data/game_data.json`, pushed to `main`, and waited for the Pages workflow. Then hard-refresh the site.
- Do not commit real SQLite databases, personal builds or credentials. The game catalogue and website source are public in a public repository.

## Quick release checklist

- [ ] `py -m pytest` and `py tests\smoke_offscreen.py` pass.
- [ ] Node website tests pass: `node --test web_tests/*.test.js` (Node 22+).
- [ ] Local website preview works.
- [ ] `build_release.bat` completes.
- [ ] Website changes are committed and pushed; Pages workflow succeeds.
- [ ] The latest full GitHub Release contains the new Windows ZIP with the standard filename.
- [ ] Live download button and fresh Windows install work.
- [ ] Share code tested desktop → website and website → desktop.
