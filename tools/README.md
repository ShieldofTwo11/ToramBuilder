# Optional capture and layout tools

The main desktop app and website do not need the original capture archive or these image-processing tools. They are retained for maintainers who want to reconstruct the game data from a new set of in-game screenshots.

The scripts need a `toram_captures/` folder plus these extra development dependencies:

```bat
py -m pip install opencv-python numpy scipy pillow pytesseract
```

The Tesseract OCR program must also be installed. It is not included in the normal Windows app download.

## Rebuild layouts

From the project's `tools` directory:

```bat
py toram_layout.py path\to\toram_captures
py toram_minimap.py path\to\toram_captures
py rebuild_skill_layouts.py path\to\toram_captures path\to\previous_skill_layouts.json ..\data\skill_layouts.json
```

`toram_layout.py` distinguishes base screenshots from selected-skill screenshots using the Skill Info button (blue or orange), stitches the views into one map, and reads each selected skill's name label with OCR. Capture order and icon matching are fallbacks. It writes a per-tree `layout.json` and `layout_check.png` for visual review.

`rebuild_skill_layouts.py` combines those positions with OCR prerequisite text and previously collected link evidence. It preserves confirmed/unverified source status and Phalanx's staggered half-column positions.

## Normal game-data maintenance

For ordinary corrections and additions, use the desktop app's skill/tree controls instead of rebuilding the capture pipeline. Then choose **Game data → Export website & release data…** to generate matching desktop and website data. See `GITHUB_PAGES_PUBLISHING.md` for the release process.

The original screenshots and capture archive are development inputs and are not included in either public download.
