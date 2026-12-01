"""Build the static GitHub Pages site archive and current Windows desktop installer.

Run from the project root (or use build_release.bat):
    python tools/build_release.py                 # website + Windows installer
    python tools/build_release.py --site-only     # website only
    python tools/build_release.py --installer-only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.game_data import validate_game_data

DIST = ROOT / "dist"
RELEASE = DIST / "release"
GITHUB_PAGES_SITE_LIMIT = 1024 * 1024 * 1024  # published-site limit; this app is far smaller
GITHUB_PAGES_FILE_LIMIT = 100 * 1024 * 1024


def app_version() -> str:
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"',
                      (ROOT / "app.py").read_text(encoding="utf-8"), re.MULTILINE)
    if not match:
        raise RuntimeError("Could not read APP_VERSION from app.py")
    return match.group(1)


def data_version() -> str:
    path = ROOT / "web" / "data" / "game_data.json"
    data = validate_game_data(json.loads(path.read_text(encoding="utf-8")))
    return str(data["data_version"])


def build_site_zip() -> Path:
    web = ROOT / "web"
    required = ["index.html", "styles.css", "js/app.js", "config.js", "data/game_data.json"]
    missing = [name for name in required if not (web / name).is_file()]
    if missing:
        raise RuntimeError("Website is incomplete; missing: " + ", ".join(missing))
    data_version()  # validate before packaging
    files = [p for p in web.rglob("*") if p.is_file()
             and "__pycache__" not in p.parts and (p.name == ".nojekyll" or p.suffix in
             {".html", ".css", ".js", ".json", ".png", ".jpg", ".svg", ".ico", ".txt", ".webmanifest"})]
    total = sum(p.stat().st_size for p in files)
    if total > GITHUB_PAGES_SITE_LIMIT:
        raise RuntimeError(f"Website is {total:,} bytes; GitHub Pages allows {GITHUB_PAGES_SITE_LIMIT:,} bytes.")
    oversized = [p for p in files if p.stat().st_size > GITHUB_PAGES_FILE_LIMIT]
    if oversized:
        raise RuntimeError("A website file exceeds GitHub Pages' 100 MB file limit: " + str(oversized[0]))
    RELEASE.mkdir(parents=True, exist_ok=True)
    output = RELEASE / "github_pages_site.zip"
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.write(path, path.relative_to(web))
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None or "index.html" not in archive.namelist():
            raise RuntimeError("The generated GitHub Pages site archive failed validation.")
    print(f"Website: {output} ({output.stat().st_size:,} bytes zipped; {total:,} bytes live)")
    return output


def find_iscc(explicit: str | None) -> str:
    candidates = [explicit, shutil.which("ISCC.exe"), shutil.which("ISCC"),
                  str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe"),
                  r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
                  r"C:\Program Files\Inno Setup 6\ISCC.exe"]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate))
    raise RuntimeError(
        "Inno Setup 6 was not found. Install it with: "
        "winget install --id JRSoftware.InnoSetup --exact")


def build_installer(version: str, iscc: str | None) -> tuple[Path, Path]:
    spec = ROOT / "packaging" / "ToramBuildStudio.spec"
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(DIST), "--workpath", str(ROOT / "build" / "pyinstaller"), str(spec),
    ], cwd=ROOT, check=True)
    executable = DIST / "ToramBuildStudio" / "ToramBuildStudio.exe"
    if not executable.is_file():
        raise RuntimeError(f"PyInstaller did not produce {executable}")
    compiler = find_iscc(iscc)
    subprocess.run([compiler, f"/DMyAppVersion={version}", str(ROOT / "packaging" / "installer.iss")],
                   cwd=ROOT, check=True)
    setup = RELEASE / "ToramBuildStudioSetup.exe"
    if not setup.is_file():
        raise RuntimeError(f"Inno Setup did not produce {setup}")

    instructions = RELEASE / "READ_ME_FIRST.txt"
    instructions.write_text(
        "TORAM BUILD STUDIO - WINDOWS\n\n"
        "1. Run ToramBuildStudioSetup.exe.\n"
        "2. Follow the setup steps. Installation is per-user and needs no administrator rights.\n"
        "3. Launch Toram Build Studio from the Start Menu or optional desktop shortcut.\n\n"
        "Python is not required. Builds are stored locally under %APPDATA%\\ToramBuildStudio.\n"
        "The installer is not code-signed, so Windows may show an unsigned-app warning.\n"
        "Only use this file from the project author's official website.\n",
        encoding="utf-8")
    download = RELEASE / "ToramBuildStudio_Windows_Download.zip"
    with zipfile.ZipFile(download, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(setup, setup.name)
        archive.write(instructions, instructions.name)
    with zipfile.ZipFile(download) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("The Windows download ZIP failed validation.")
    print(f"Installer: {setup} ({setup.stat().st_size:,} bytes)")
    print(f"Download ZIP: {download} ({download.stat().st_size:,} bytes)")
    return setup, download


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--site-only", action="store_true")
    group.add_argument("--installer-only", action="store_true")
    parser.add_argument("--version", default=app_version())
    parser.add_argument("--iscc", help="Optional full path to Inno Setup's ISCC.exe")
    args = parser.parse_args()
    RELEASE.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    if not args.installer_only:
        outputs.append(build_site_zip())
    if not args.site_only:
        _, download = build_installer(args.version, args.iscc)
        outputs.append(download)
    info = {
        "app_version": args.version, "data_version": data_version(),
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": [{"name": p.name, "bytes": p.stat().st_size, "sha256": sha256(p)} for p in outputs],
    }
    (RELEASE / "BUILD_INFO.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print("Release complete. Outputs are in", RELEASE)


if __name__ == "__main__":
    main()
