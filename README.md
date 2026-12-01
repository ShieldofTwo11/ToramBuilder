# Toram Build Studio

A fan-made build planner for **Toram Online**. Experiment with skills and stats, keep multiple character builds, and share your ideas with other players—without creating an account.

## Use the planner

- **[Open the web planner](https://shieldoftwo11.github.io/ToramBuilder/)**
- **[Download the Windows app](https://github.com/ShieldofTwo11/ToramBuilder/releases/latest/download/ToramBuildStudio_Windows_Download.zip)**
- [View all releases](https://github.com/ShieldofTwo11/ToramBuilder/releases)

## What you can do

- Browse **412 skills across 27 skill trees** in the currently bundled catalogue.
- Create multiple builds and save skill levels, stat allocations, available points, character details, and notes.
- See skill descriptions, MP costs, weapon information, and prerequisite connections.
- Keep your most-used trees at the top of the list.
- Share a build with a copy-and-paste code or a JSON file.
- Browse the catalogue before creating a build.

Prerequisite problems are shown as warnings, not restrictions, so you can plan freely.

## Website or Windows?

| | Web planner | Windows app |
|---|---|---|
| Create and edit personal builds | Yes | Yes |
| Save builds on your device | In your browser | On your PC |
| Share codes and JSON files | Yes | Yes |
| Short local build IDs | No | Yes |
| Add or edit game skills and trees | No | Yes |
| Import or export game-data updates | No | Yes |

The Windows app is the maintenance version. It includes the tools used to correct or add game content. The public website keeps that content read-only.

## Install on Windows

1. Download the Windows ZIP above.
2. Extract it.
3. Run `ToramBuildStudioSetup.exe`.
4. Follow the setup steps and launch **Toram Build Studio** from the Start Menu or desktop shortcut.

You do not need Python or administrator rights. Windows may mention that the app is unsigned because the installer does not have a code-signing certificate.

Desktop builds are saved at:

```text
%APPDATA%\ToramBuildStudio\toram_builds.sqlite3
```

## Share a build

1. Open a build and choose **Copy share code**.
2. Send the code to another player.
3. They choose **Open share code…**, paste it, and open the build.

That is all—there is no online account or build server. A share code is a snapshot of the build at the moment you copy it, not a live link. It is encoded rather than encrypted, so avoid putting private information in shared notes. JSON export/import is also available when a file is more convenient.

## Your data stays local

Web builds are stored in your browser. Desktop builds are stored on your PC. Neither version uploads your builds automatically.

Clearing browser data, using a private window, or switching to a different website address can make web builds unavailable. Keep a share code or JSON backup of anything important.

## A note about game data

The catalogue and layouts were reconstructed from in-game screenshots and OCR text. Although placements and descriptions have been cleaned up, mistakes are still possible. Dashed prerequisite lines are unverified, and a missing prerequisite level defaults to the project rule of **Lv5**.

The app uses neutral text labels rather than Toram's original skill artwork. Skill levels and stats are chosen manually; automated build and equipment recommendations are not part of this version.

## For developers and maintainers

Run the desktop app from source with Python 3.10 or newer:

```bat
py -m pip install -r requirements.txt
py app.py
```

Run the tests:

```bat
py -m pip install pytest
py -m pytest
py tests\smoke_offscreen.py
node --test web_tests/*.test.js
```

Build the website archive and Windows installer:

```bat
build_release.bat
```

- **[GitHub Pages and release guide](GITHUB_PAGES_PUBLISHING.md)** — publishing, updating the site, and maintaining game data
- **[Capture and layout tools](tools/README.md)** — optional technical details about rebuilding the catalogue from screenshots
- **[Changelog](CHANGELOG.md)**

Toram Build Studio is an independent fan project and is not affiliated with or endorsed by the publisher of Toram Online.
