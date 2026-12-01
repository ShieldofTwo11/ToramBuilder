from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QPushButton, QSpinBox, QSplitter, QTabWidget,
    QTextBrowser, QTextEdit, QVBoxLayout, QWidget
)

from core.game_data import import_game_data as apply_game_data
from core.game_data import validate_game_data, write_release_data
from core.rules import MAX_SKILL_LEVEL, STAT_NAMES, skill_point_summary, stat_point_summary, clamp_skill_level
from core.sharing import decode_share_code, encode_share_code
from core.storage import Storage
from core.tree_layout import (
    DEFAULT_PREREQ_LEVEL, describe_links, layouts_from_dict, prerequisite_warnings
)
from ui.tree_view import SkillTreeView

APP_VERSION = "0.3.0"

ROOT = Path(__file__).resolve().parent

APP_STYLE = """
QMainWindow, QWidget { background: #171b24; color: #e7eaf0; }
QWidget#sidebar { background: #202633; }
QLabel#muted { color: #9aa5b5; }
QLabel#sectionTitle { font-size: 17px; font-weight: 700; }
QLineEdit, QSpinBox, QComboBox, QTextEdit, QTextBrowser, QListWidget, QTableWidget {
  background: #222a38; color: #e7eaf0; border: 1px solid #394456; border-radius: 6px; padding: 6px;
  selection-background-color: #435d83;
}
QHeaderView::section { background: #2a3444; color: #dce3ee; border: 0; padding: 7px; font-weight: 600; }
QPushButton { background: #34445d; color: #f3f6fb; border: 1px solid #50627c; border-radius: 6px; padding: 8px 12px; }
QPushButton:hover { background: #405775; }
QPushButton#primary { background: #426b9e; border-color: #5c83b5; font-weight: 700; }
QTabWidget::pane { border: 1px solid #394456; border-radius: 6px; }
QTabBar::tab { background: #222a38; padding: 9px 15px; border-top-left-radius: 5px; border-top-right-radius: 5px; }
QTabBar::tab:selected { background: #34445d; }
QFrame#panel { background: #202633; border: 1px solid #394456; border-radius: 8px; }
QListWidget#treeList { font-size: 14px; font-weight: 600; padding: 4px; }
QListWidget#treeList::item { padding: 8px 10px; border-radius: 4px; }
QListWidget#treeList::item:selected { background: #426b9e; color: white; }
QFrame#skillCard { background: #202633; border: 1px solid #2a3444; border-radius: 6px; padding: 6px; }
QFrame#skillCard:hover { border-color: #426b9e; }
"""


class NewBuildDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create a build")
        self.setMinimumWidth(360)
        layout = QFormLayout(self)
        self.name = QLineEdit("New build")
        self.character = QLineEdit()
        self.skill_points = QSpinBox(); self.skill_points.setRange(0, 9999); self.skill_points.setValue(0)
        self.stat_points = QSpinBox(); self.stat_points.setRange(0, 9999); self.stat_points.setValue(0)
        layout.addRow("Build name", self.name)
        layout.addRow("Character name (optional)", self.character)
        layout.addRow("Available skill points", self.skill_points)
        layout.addRow("Available stat points", self.stat_points)
        note = QLabel("Point totals are personal inputs, not assumed game maximums.")
        note.setWordWrap(True); note.setObjectName("muted")
        layout.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addRow(buttons)


class ShareCodeDialog(QDialog):
    """Paste and open a portable build code without requiring keyboard shortcuts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Open share code")
        self.setMinimumSize(560, 300)
        layout = QVBoxLayout(self)
        note = QLabel("Paste a Toram Build Studio share code below. The build is reconstructed "
                      "locally; no account or internet connection is needed.")
        note.setWordWrap(True); note.setObjectName("muted"); layout.addWidget(note)
        self.code = QTextEdit()
        self.code.setPlaceholderText("TBS1…")
        self.code.setAcceptRichText(False)
        layout.addWidget(self.code, 1)
        paste_btn = QPushButton("Paste from clipboard")
        paste_btn.clicked.connect(self.paste_from_clipboard)
        layout.addWidget(paste_btn)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        open_btn = buttons.addButton("Open shared build", QDialogButtonBox.ButtonRole.AcceptRole)
        open_btn.setObjectName("primary")
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def paste_from_clipboard(self):
        self.code.setPlainText(QApplication.clipboard().text())

    def share_code(self) -> str:
        return self.code.toPlainText().strip()


class SkillDialog(QDialog):
    """Add or edit a skill: catalogue fields, tree position and (when editing) incoming
    prerequisite links. Positions use the same grid as the tree screenshots; Phalanx-style
    half-column steps are allowed (e.g. 1.5)."""

    def __init__(self, parent=None, trees=None, title="Skill", skill: dict | None = None,
                 links: dict[str, dict] | None = None, tree_skills: list[dict] | None = None,
                 new_tree: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(430)
        self.is_edit = skill is not None
        self.is_new_tree = new_tree and not self.is_edit
        form = QFormLayout(self)

        self.name = QLineEdit(skill['name'] if skill else "")
        self.name.setPlaceholderText("Skill name as shown in game")
        form.addRow("Name", self.name)

        self.tree_combo = QComboBox()
        self.tree_combo.setEditable(not self.is_edit)
        for t in (trees or []):
            self.tree_combo.addItem(t)
        if self.is_edit:
            self.tree_combo.setEnabled(False)
        elif self.is_new_tree:
            # a brand-new tree is created together with its first skill
            self.tree_combo.setCurrentText("")
            self.tree_combo.lineEdit().setPlaceholderText("New skill tree name (e.g. Templar)")
        elif trees:
            self.tree_combo.setCurrentIndex(0)
        form.addRow("Skill tree", self.tree_combo)

        self.mp = QSpinBox(); self.mp.setRange(-1, 9999)
        self.mp.setSpecialValueText("Unknown")
        self.mp.setValue(skill['mp_cost'] if skill and skill['mp_cost'] is not None else -1)
        form.addRow("MP cost", self.mp)

        self.passive = QCheckBox("Passive skill")
        self.passive.setChecked(bool(skill['passive']) if skill else False)
        form.addRow("", self.passive)

        self.weapons = QLineEdit(skill['weapon_text'] or "" if skill else "")
        self.weapons.setPlaceholderText("Comma separated, e.g. Sword, Staff (leave empty if none)")
        form.addRow("Weapons", self.weapons)

        self.description = QTextEdit()
        self.description.setPlainText(skill['description'] or "" if skill else "")
        self.description.setMaximumHeight(110)
        form.addRow("Description", self.description)

        pos_note = QLabel("Tree position: column / row on the skill grid (0 = top-left of the tree).")
        pos_note.setObjectName("muted")
        form.addRow(pos_note)
        pos_row = QHBoxLayout()
        self.col = QDoubleSpinBox(); self.col.setRange(0, 60); self.col.setDecimals(1)
        self.col.setSingleStep(0.5)
        self.row = QDoubleSpinBox(); self.row.setRange(0, 120); self.row.setDecimals(1)
        self.row.setSingleStep(0.5)
        if skill:
            layout_of = self.parent().layouts.get(skill['tree_name']) if hasattr(self.parent(), "layouts") else None
            if layout_of and skill['name'] in layout_of.nodes:
                c, r = layout_of.nodes[skill['name']]
                self.col.setValue(float(c))
                self.row.setValue(float(r))
        pos_row.addWidget(QLabel("Col")); pos_row.addWidget(self.col)
        pos_row.addSpacing(12)
        pos_row.addWidget(QLabel("Row")); pos_row.addWidget(self.row)
        pos_row.addStretch(1)
        form.addRow(pos_row)

        # incoming prerequisite links (edit mode only)
        self.links: list[tuple[str, int | None]] = []
        self.link_list = QListWidget()
        self.link_list.setMaximumHeight(90)
        if links:
            for parent_name, l in links.items():
                self.links.append((parent_name, l.get("required_level")))
        self._refresh_links()
        if self.is_edit:
            form.addRow("Requires (prerequisites)", self.link_list)
            link_row = QHBoxLayout()
            self.new_link_combo = QComboBox()
            others = [s['name'] for s in (tree_skills or []) if s['name'] != skill['name']]
            self.new_link_combo.addItems(others)
            self.new_link_combo.setEditable(True)
            self.new_link_level = QSpinBox(); self.new_link_level.setRange(1, 10)
            self.new_link_level.setValue(DEFAULT_PREREQ_LEVEL)
            add_btn = QPushButton("Add")
            add_btn.clicked.connect(self._add_link)
            rm_btn = QPushButton("Remove selected")
            rm_btn.clicked.connect(self._remove_link)
            link_row.addWidget(QLabel("Parent")); link_row.addWidget(self.new_link_combo, 1)
            link_row.addWidget(QLabel("Lv")); link_row.addWidget(self.new_link_level)
            link_row.addWidget(add_btn); link_row.addWidget(rm_btn)
            form.addRow(link_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _refresh_links(self):
        self.link_list.clear()
        for parent_name, level in self.links:
            lvl = f" Lv{level}" if level else f" Lv{DEFAULT_PREREQ_LEVEL}"
            self.link_list.addItem(f"{parent_name}{lvl}")

    def _add_link(self):
        parent = self.new_link_combo.currentText().strip()
        if not parent:
            return
        self.links = [(p, l) for p, l in self.links if p != parent]
        self.links.append((parent, self.new_link_level.value()))
        self._refresh_links()

    def _remove_link(self):
        row = self.link_list.currentRow()
        if 0 <= row < len(self.links):
            self.links.pop(row)
            self._refresh_links()

    def values(self) -> dict:
        tree_name = self.tree_combo.currentText().strip()
        return {
            "name": self.name.text().strip(),
            "tree_name": tree_name,
            "tree_key": tree_name.replace(" ", "_") + "_Skill",
            "mp_cost": None if self.mp.value() < 0 else self.mp.value(),
            "mp_unknown": self.mp.value() < 0,
            "passive": self.passive.isChecked(),
            "weapon_text": self.weapons.text().strip(),
            "description": self.description.toPlainText().strip(),
            "col": self.col.value(),
            "row": self.row.value(),
            "links": list(self.links),
        }


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Toram Build Studio {APP_VERSION}")
        self.resize(1360, 850)
        self.storage = Storage()
        imported = self.storage.import_skill_source(ROOT / "data" / "skills_source.json")
        self.storage.import_layouts(ROOT / "data" / "skill_layouts.json")
        if self.storage.get_meta("descriptions_cleaned_v1") != "1":
            fixed = self.storage.cleanup_descriptions()
            self.storage.set_meta("descriptions_cleaned_v1", "1")
            if fixed:
                self._startup_note = f"Cleaned OCR artifacts out of {fixed} skill descriptions."
        self.build: dict | None = None
        self._loading = False
        self.layouts = self._load_layouts()
        self._current_tree: str | None = None
        self._current_skills: list[dict] = []
        self._detail_skill_id: int | None = None
        self._startup_note = ""
        self._build_ui()
        self.refresh_build_list()
        note = f" {self._startup_note}" if self._startup_note else ""
        self.statusBar().showMessage(f"Skill catalogue loaded: {imported} captured skills across "
                                     f"{len(self.storage.list_trees())} trees.{note}")

    def _load_layouts(self) -> dict:
        """Layouts come from the database (kept in sync with data/skill_layouts.json by fingerprint);
        user edits made in the app live there too."""
        try:
            return layouts_from_dict(self.storage.load_layouts())
        except Exception as exc:   # noqa: BLE001 - the planner still works without layouts
            self.statusBar().showMessage(f"Skill-tree layouts could not be loaded: {exc}")
            return {}

    def _build_ui(self):
        central = QWidget(); root = QHBoxLayout(central); root.setContentsMargins(12, 12, 12, 12)
        splitter = QSplitter(Qt.Orientation.Horizontal)

        side = QWidget(); side.setObjectName("sidebar"); side.setMinimumWidth(245); side.setMaximumWidth(330)
        sl = QVBoxLayout(side)
        heading = QLabel("TORAM BUILD STUDIO"); heading.setStyleSheet("font-size:16px;font-weight:800;letter-spacing:1px;")
        sl.addWidget(heading)
        sub = QLabel("Personal desktop preview"); sub.setObjectName("muted"); sl.addWidget(sub)
        sl.addSpacing(12)
        sl.addWidget(QLabel("YOUR BUILDS"))
        self.build_list = QListWidget(); self.build_list.currentItemChanged.connect(self.on_build_selected)
        sl.addWidget(self.build_list, 1)
        new_btn = QPushButton("＋  New build"); new_btn.setObjectName("primary"); new_btn.clicked.connect(self.create_build)
        sl.addWidget(new_btn)
        open_id_btn = QPushButton("Open build ID…")
        open_id_btn.setToolTip("Open a build ID that is already stored on this PC.")
        open_id_btn.clicked.connect(self.open_build_id)
        sl.addWidget(open_id_btn)
        open_code_btn = QPushButton("Open share code…")
        open_code_btn.setToolTip("Paste a self-contained build code from another player.")
        open_code_btn.clicked.connect(self.open_share_code)
        sl.addWidget(open_code_btn)
        self.delete_btn = QPushButton("Delete selected build"); self.delete_btn.clicked.connect(self.delete_build)
        sl.addWidget(self.delete_btn)
        foot = QLabel("Saved locally on this PC\nNo account or internet required")
        foot.setObjectName("muted"); foot.setWordWrap(True); sl.addWidget(foot)
        splitter.addWidget(side)

        main = QWidget(); ml = QVBoxLayout(main); ml.setContentsMargins(16, 4, 4, 4)
        top = QHBoxLayout()
        self.build_title = QLabel("Select or create a build"); self.build_title.setObjectName("sectionTitle")
        top.addWidget(self.build_title, 1)
        self.status_combo = QComboBox(); self.status_combo.addItems(["In Progress", "Experimental", "Complete"])
        self.status_combo.currentTextChanged.connect(self.on_status_changed)
        top.addWidget(QLabel("Status")); top.addWidget(self.status_combo)
        save_btn = QPushButton("Save build"); save_btn.setObjectName("primary"); save_btn.clicked.connect(self.save_current)
        top.addWidget(save_btn)
        ml.addLayout(top)

        self.tabs = QTabWidget()
        self.overview_tab = self._make_overview_tab()
        self.skills_tab = self._make_skills_tab()
        self.stats_tab = self._make_stats_tab()
        self.tabs.addTab(self.overview_tab, "Overview & notes")
        self.tabs.addTab(self.skills_tab, "Skill planner")
        self.tabs.addTab(self.stats_tab, "Stat allocation")
        ml.addWidget(self.tabs, 1)
        splitter.addWidget(main); splitter.setStretchFactor(1, 1); splitter.setSizes([270, 1090])
        root.addWidget(splitter); self.setCentralWidget(central)

        file_menu = self.menuBar().addMenu("File")
        new_action = QAction("New build", self); new_action.triggered.connect(self.create_build); file_menu.addAction(new_action)
        save_action = QAction("Save", self); save_action.setShortcut("Ctrl+S"); save_action.triggered.connect(self.save_current); file_menu.addAction(save_action)
        file_menu.addSeparator()
        export_action = QAction("Export build to file…", self)
        export_action.triggered.connect(self.export_build_file); file_menu.addAction(export_action)
        import_action = QAction("Import build from file…", self)
        import_action.triggered.connect(self.import_build_file); file_menu.addAction(import_action)
        file_menu.addSeparator()
        exit_action = QAction("Exit", self); exit_action.triggered.connect(self.close); file_menu.addAction(exit_action)

        data_menu = self.menuBar().addMenu("Game data")
        import_data_action = QAction("Import game data update…", self)
        import_data_action.setToolTip("Apply a game-data snapshot; a database backup is created first.")
        import_data_action.triggered.connect(self.import_game_data_update)
        data_menu.addAction(import_data_action)
        export_data_action = QAction("Export website && release data…", self)
        export_data_action.setToolTip("Generate matching website and desktop data from the current catalogue.")
        export_data_action.triggered.connect(self.export_game_data_release)
        data_menu.addAction(export_data_action)

    def _make_overview_tab(self):
        page = QWidget(); layout = QVBoxLayout(page)
        form = QFormLayout()
        self.character_name = QLineEdit(); self.character_name.textChanged.connect(self.on_basic_changed)
        self.build_name = QLineEdit(); self.build_name.textChanged.connect(self.on_basic_changed)
        self.available_sp = QSpinBox(); self.available_sp.setRange(0, 9999); self.available_sp.valueChanged.connect(self.on_basic_changed)
        self.available_stat = QSpinBox(); self.available_stat.setRange(0, 9999); self.available_stat.valueChanged.connect(self.on_basic_changed)
        form.addRow("Build name", self.build_name); form.addRow("Character name", self.character_name)
        form.addRow("Available skill points", self.available_sp); form.addRow("Available stat points", self.available_stat)
        layout.addLayout(form)
        share_row = QHBoxLayout()
        share_row.addWidget(QLabel("Build ID"))
        self.build_share_id = QLineEdit()
        self.build_share_id.setReadOnly(True)
        self.build_share_id.setMaximumWidth(135)
        self.build_share_id.setPlaceholderText("No build selected")
        share_row.addWidget(self.build_share_id)
        self.copy_id_btn = QPushButton("Copy ID")
        self.copy_id_btn.clicked.connect(self.copy_build_id)
        share_row.addWidget(self.copy_id_btn)
        self.copy_code_btn = QPushButton("Copy share code")
        self.copy_code_btn.setToolTip("Copy a self-contained code another player can paste into their app.")
        self.copy_code_btn.clicked.connect(self.copy_share_code)
        share_row.addWidget(self.copy_code_btn)
        share_row.addStretch(1)
        layout.addLayout(share_row)
        share_note = QLabel("The short ID opens builds saved on this PC. The share code carries the "
                            "whole build to another PC without a server.")
        share_note.setObjectName("muted"); share_note.setWordWrap(True); layout.addWidget(share_note)
        info = QLabel("These are values you enter for this character. There is no fixed maximum assumed by the app.")
        info.setObjectName("muted"); info.setWordWrap(True); layout.addWidget(info)
        layout.addWidget(QLabel("Build notes"))
        self.notes = QTextEdit(); self.notes.setPlaceholderText("Ideas, goals, combos to test, equipment assumptions, or anything else...")
        self.notes.textChanged.connect(self.on_basic_changed); layout.addWidget(self.notes, 1)
        self.summary = QLabel("Skill points: —     Stat points: —"); self.summary.setStyleSheet("font-size:14px;font-weight:700;padding:10px;background:#202633;border-radius:6px;")
        layout.addWidget(self.summary)
        return page

    def _make_skills_tab(self):
        page = QWidget(); layout = QVBoxLayout(page)
        
        toolbar = QHBoxLayout()
        self.planner_sp_label = QLabel("Skill Points: —")
        self.planner_sp_label.setStyleSheet("font-weight: bold; font-size: 14px; color: #426b9e;")
        toolbar.addWidget(self.planner_sp_label)
        toolbar.addStretch(1)
        self.edit_mode_check = QCheckBox("Move skills (edit mode)")
        self.edit_mode_check.setToolTip("Drag a skill circle to move it; it snaps to the tree grid.")
        self.edit_mode_check.toggled.connect(self.on_edit_mode_toggled)
        toolbar.addWidget(self.edit_mode_check)
        self.add_skill_btn = QPushButton("＋ Add skill")
        self.add_skill_btn.clicked.connect(self.on_add_skill)
        toolbar.addWidget(self.add_skill_btn)
        self.add_tree_btn = QPushButton("＋ Add skill tree")
        self.add_tree_btn.clicked.connect(self.on_add_skill_tree)
        toolbar.addWidget(self.add_tree_btn)
        self.edit_skill_btn = QPushButton("✎ Edit skill")
        self.edit_skill_btn.clicked.connect(self.on_edit_skill)
        toolbar.addWidget(self.edit_skill_btn)
        self.delete_skill_btn = QPushButton("🗑 Delete skill")
        self.delete_skill_btn.clicked.connect(self.on_delete_skill)
        toolbar.addWidget(self.delete_skill_btn)
        layout.addLayout(toolbar)

        main_splitter = QSplitter(Qt.Orientation.Horizontal)

        # LEFT: Tree list
        tree_widget = QWidget()
        tree_widget.setMinimumWidth(210)
        tree_widget.setMaximumWidth(280)
        tree_layout = QVBoxLayout(tree_widget)
        tree_layout.setContentsMargins(0, 0, 0, 0)
        tree_layout.addWidget(QLabel("Skill Trees"))
        self.tree_list = QListWidget()
        self.tree_list.setObjectName("treeList")
        self.tree_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree_list.currentTextChanged.connect(self.on_tree_selected)
        tree_layout.addWidget(self.tree_list, 1)
        main_splitter.addWidget(tree_widget)
        main_splitter.setCollapsible(0, False)

        # RIGHT: Selected tree (graphical layout) + details
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(10, 0, 0, 0)

        head = QHBoxLayout()
        self.tree_title = QLabel("Select a skill tree")
        self.tree_title.setStyleSheet("font-size: 18px; font-weight: 700; color: #ffffff; margin-bottom: 5px;")
        head.addWidget(self.tree_title)
        head.addStretch(1)
        legend = QLabel("Solid = confirmed · Dashed = unverified · Wheel = zoom · drag = pan · double-click = re-fit"
                        " · Edit mode: drag circles to move, Shift+click two skills to draw a line, click a line to remove it")
        legend.setObjectName("muted")
        head.addWidget(legend)
        right_layout.addLayout(head)

        self.tree_view = SkillTreeView()
        self.tree_view.skillClicked.connect(self.show_selected_skill)
        self.tree_view.levelEdited.connect(self.on_skill_level_changed)
        self.tree_view.nodeMoved.connect(self.on_node_moved)
        self.tree_view.linkCreateRequested.connect(self.on_link_create_requested)
        self.tree_view.linkRemoveRequested.connect(self.on_link_remove_requested)
        right_layout.addWidget(self.tree_view, 4)

        self.planner_warn_label = QLabel("")
        self.planner_warn_label.setWordWrap(True)
        self.planner_warn_label.setStyleSheet("color: #e5a04d;")
        right_layout.addWidget(self.planner_warn_label)

        detail_row = QHBoxLayout()
        self.detail_name = QLabel("No skill selected")
        self.detail_name.setStyleSheet("font-weight: 700; font-size: 14px;")
        detail_row.addWidget(self.detail_name, 1)
        detail_row.addWidget(QLabel("Level"))
        self.detail_level = QSpinBox()
        self.detail_level.setRange(0, MAX_SKILL_LEVEL)
        self.detail_level.setEnabled(False)
        self.detail_level.valueChanged.connect(self.on_detail_level_changed)
        detail_row.addWidget(self.detail_level)
        right_layout.addLayout(detail_row)

        self.skill_description = QTextBrowser()
        self.skill_description.setMinimumHeight(140)
        self.skill_description.setPlaceholderText("Click a skill in the tree to see its description, weapon requirements, prerequisites and source notes.")
        right_layout.addWidget(self.skill_description, 2)

        main_splitter.addWidget(right_widget)
        main_splitter.setStretchFactor(0, 0)   # keep the tree names readable; extra width goes right
        main_splitter.setStretchFactor(1, 1)
        main_splitter.setSizes([220, 900])
        layout.addWidget(main_splitter, 1)

        return page

    def _make_stats_tab(self):
        page = QWidget(); layout = QVBoxLayout(page)
        intro = QLabel("Enter the stat points invested in this build. The app does not assume a maximum stat-point total.")
        intro.setWordWrap(True); intro.setObjectName("muted"); layout.addWidget(intro)
        self.stat_inputs: dict[str, QSpinBox] = {}
        form = QFormLayout()
        for stat in STAT_NAMES:
            spin = QSpinBox(); spin.setRange(0, 9999); spin.valueChanged.connect(self.on_stat_changed)
            self.stat_inputs[stat] = spin; form.addRow(stat, spin)
        layout.addLayout(form)
        self.stat_summary = QLabel("Stat points: —"); self.stat_summary.setStyleSheet("font-size:14px;font-weight:700;padding:10px;background:#202633;border-radius:6px;")
        layout.addWidget(self.stat_summary)
        layout.addStretch(1)
        return page

    def refresh_build_list(self, select_id: int | None = None):
        self.build_list.blockSignals(True); self.build_list.clear(); selected = None
        for b in self.storage.list_builds():
            label = f"{b['name']}  ·  {b['status']}"
            item = QListWidgetItem(label); item.setData(Qt.ItemDataRole.UserRole, b['id'])
            item.setToolTip(f"Build ID: {b.get('share_id') or 'Not assigned'}\nOpen the Overview tab to copy or share this build.")
            self.build_list.addItem(item)
            if select_id and b['id'] == select_id: selected = item
        self.build_list.blockSignals(False)
        if selected:
            self.build_list.setCurrentItem(selected)
        elif self.build_list.count():
            self.build_list.setCurrentRow(0)
        else:
            self.load_build(None)

    def create_build(self):
        dlg = NewBuildDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted: return
        build = {"name": dlg.name.text().strip() or "Untitled build", "character_name": dlg.character.text().strip(),
                 "status": "In Progress", "available_skill_points": dlg.skill_points.value(),
                 "available_stat_points": dlg.stat_points.value(), "skill_levels": {},
                 "stat_allocations": {s: 0 for s in STAT_NAMES}, "notes": ""}
        build_id = self.storage.save_build(build)
        self.refresh_build_list(build_id)

    # ------------------------------------------------------------------ build IDs and sharing
    def copy_build_id(self):
        if not self.build:
            return
        share_id = self.build.get("share_id") or ""
        QApplication.clipboard().setText(share_id)
        self.statusBar().showMessage(f"Build ID copied: {share_id}", 3000)

    def copy_share_code(self):
        if not self.build:
            QMessageBox.information(self, "No build selected", "Create or select a build first.")
            return
        try:
            payload = self.storage.export_build(int(self.build["id"]))
            code = encode_share_code(payload)
        except (TypeError, ValueError) as exc:
            QMessageBox.warning(self, "Could not share build", str(exc))
            return
        QApplication.clipboard().setText(code)
        self.statusBar().showMessage(
            f"Share code copied ({len(code)} characters). Another player can use Open share code…", 5000)

    def open_build_id(self):
        code, ok = QInputDialog.getText(self, "Open build ID",
                                        "Build ID saved on this PC (for example K7M2X-9Q4TD):")
        if not ok or not code.strip():
            return
        if not self.open_build_by_share_id(code):
            QMessageBox.warning(self, "Build not found",
                                "No local build has that ID. To open a build from another player, "
                                "use Open share code… or import their share file.")

    def open_build_by_share_id(self, code: str) -> bool:
        """Open a local build by ID. Returns False when the ID is not stored here."""
        build = self.storage.get_build_by_share_id(code)
        if not build:
            return False
        self.refresh_build_list(select_id=int(build["id"]))
        self.load_build(int(build["id"]))
        self.statusBar().showMessage(f"Opened build {build.get('share_id', '')}", 3000)
        return True

    def open_share_code(self):
        dlg = ShareCodeDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.share_code():
            return
        try:
            payload = decode_share_code(dlg.share_code())
            self._confirm_and_import(payload)
        except (TypeError, ValueError) as exc:
            QMessageBox.warning(self, "Could not open share code", str(exc))

    def _confirm_and_import(self, payload: dict):
        """Confirm replacement of a matching local ID, then import and show the result."""
        existing = self.storage.get_build_by_share_id(str(payload.get("share_id") or ""))
        if existing:
            answer = QMessageBox.question(
                self, "Replace existing build?",
                f"A local build named '{existing['name']}' already uses ID {existing.get('share_id')}.\n"
                "Replace it with the shared snapshot? This cannot be undone.")
            if answer != QMessageBox.StandardButton.Yes:
                return None
        result = self.import_shared_payload(payload)
        action = "Updated" if result["replaced"] else "Imported"
        missing = result["missing_skills"]
        if missing:
            shown = ", ".join(missing[:8]) + ("…" if len(missing) > 8 else "")
            QMessageBox.warning(
                self, "Build imported with missing skills",
                f"{action} the build, but {len(missing)} skill(s) could not be matched in this "
                f"catalogue: {shown}\n\nAll other build data was imported.")
        else:
            QMessageBox.information(self, "Build shared successfully",
                                    f"{action} '{self.build['name']}' with all skill levels and stats.")
        return result

    def import_shared_payload(self, payload: dict) -> dict:
        """Import an already decoded snapshot and select it (no modal dialogs)."""
        result = self.storage.import_build(payload)
        build_id = int(result["build_id"])
        self.refresh_build_list(select_id=build_id)
        self.load_build(build_id)
        self.statusBar().showMessage(f"Shared build opened: {self.build.get('share_id', '')}", 3500)
        return result

    def export_build_file(self):
        if not self.build:
            QMessageBox.information(self, "No build selected", "Create or select a build first.")
            return
        share_id = self.build.get("share_id") or "build"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export shared build", f"ToramBuild_{share_id}.toram.json",
            "Toram shared builds (*.toram.json *.json);;All files (*)")
        if not path:
            return
        try:
            payload = self.storage.export_build(int(self.build["id"]))
            Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except (OSError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, "Could not export build", str(exc))
            return
        self.statusBar().showMessage(f"Build exported to {path}", 5000)

    def import_build_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import shared build", "", "Toram shared builds (*.toram.json *.json);;All files (*)")
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("The share file does not contain a build object.")
            self._confirm_and_import(payload)
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "Could not import build", str(exc))

    # ------------------------------------------------------------------ game-data maintenance
    def export_game_data_release(self):
        """Export one owner-maintained snapshot for both the static site and desktop release."""
        from datetime import datetime
        default_version = datetime.now().strftime("%Y.%m.%d")
        version, ok = QInputDialog.getText(
            self, "Game-data version", "Version label shown for this game-data release:",
            text=default_version)
        if not ok or not version.strip():
            return
        directory = QFileDialog.getExistingDirectory(
            self, "Choose the project or release folder", str(ROOT),
            QFileDialog.Option.ShowDirsOnly)
        if not directory:
            return
        answer = QMessageBox.question(
            self, "Export generated game data",
            "This writes matching files into the selected folder's data/ and web/data/ directories.\n"
            "Existing generated JSON files there will be replaced. Personal builds are not included.\n\n"
            "Continue?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            paths = write_release_data(self.storage, Path(directory), version)
        except (OSError, TypeError, ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Could not export game data", str(exc))
            return
        files = "\n".join(str(path.relative_to(directory)) for path in paths.values())
        QMessageBox.information(self, "Game data exported",
                                f"Version {version.strip()} exported successfully:\n\n{files}")
        self.statusBar().showMessage("Website and desktop game data exported", 4000)

    def import_game_data_update(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import game data update", "", "Toram game data (game_data.json *.json);;All files (*)")
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            validate_game_data(payload)
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "Invalid game-data file", str(exc))
            return
        current_version = self.storage.get_meta("game_data_version") or "unknown"
        answer = QMessageBox.question(
            self, "Apply game-data update",
            f"Current version: {current_version}\nNew version: {payload['data_version']}\n\n"
            "This updates catalogue fields, positions, and prerequisite links for the supplied trees. "
            "It may overwrite local skill/tree edits, and skills missing from the file are kept.\n\n"
            "Your builds and invested levels are preserved. A database backup will be created first. Continue?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        from datetime import datetime
        backup = self.storage.path.parent / "backups" / (
            "before_game_data_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".sqlite3")
        try:
            self.storage.backup_to(backup)
            result = apply_game_data(self.storage, payload)
        except (OSError, TypeError, ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Could not apply game data",
                                f"{exc}\n\nThe database was not intentionally changed. "
                                f"If a backup was created, it is at:\n{backup}")
            return
        build_id = int(self.build["id"]) if self.build else None
        detail_id = self._detail_skill_id
        self.layouts = self._load_layouts()
        if build_id is not None:
            self.load_build(build_id)
        else:
            self._refresh_tree_list()
        self._reload_current_tree(select_skill_id=detail_id if detail_id and self.storage.get_skill(detail_id) else None)
        QMessageBox.information(
            self, "Game data updated",
            f"Applied version {payload['data_version']}:\n"
            f"{result['added']} added, {result['updated']} updated, {result['unchanged']} unchanged.\n\n"
            f"Backup saved to:\n{backup}")

    def on_build_selected(self, current, previous):
        if current:
            self.load_build(current.data(Qt.ItemDataRole.UserRole))

    def load_build(self, build_id: int | None):
        self._loading = True
        self.build = self.storage.get_build(build_id) if build_id else None
        enabled = self.build is not None

        # The planner is browsable without a build (view only); levels become editable with one
        self.tree_list.setEnabled(True)
        self.tree_view.setEnabled(True)
        self.skill_description.setEnabled(True)
        self.detail_level.setEnabled(enabled and self._detail_skill_id is not None)
        self.edit_skill_btn.setEnabled(self._detail_skill_id is not None)
        self.delete_skill_btn.setEnabled(self._detail_skill_id is not None)

        for widget in [self.build_name, self.character_name, self.available_sp, self.available_stat, self.notes, self.status_combo]:
            widget.setEnabled(enabled)
        for spin in self.stat_inputs.values(): spin.setEnabled(enabled)
        self.delete_btn.setEnabled(enabled)
        self.copy_id_btn.setEnabled(enabled)
        self.copy_code_btn.setEnabled(enabled)
        self.build_share_id.setText(self.build.get("share_id", "") if self.build else "")
        
        if not self.build:
            self.build_title.setText("Select or create a build")
            self.build_name.clear(); self.character_name.clear(); self.available_sp.setValue(0); self.available_stat.setValue(0)
            self.notes.clear(); self.status_combo.setCurrentText("In Progress")
            for spin in self.stat_inputs.values(): spin.setValue(0)
            self._loading = False
            self._refresh_tree_list()
            self.update_summaries()
            return
            
        b = self.build
        self.build_title.setText(b['name'])
        self.build_name.setText(b['name']); self.character_name.setText(b['character_name'])
        self.available_sp.setValue(b['available_skill_points']); self.available_stat.setValue(b['available_stat_points'])
        self.notes.setPlainText(b['notes']); self.status_combo.setCurrentText(b['status'])
        for stat, spin in self.stat_inputs.items(): spin.setValue(int(b['stat_allocations'].get(stat, 0)))
        self._loading = False
        self._refresh_tree_list()
        self.update_summaries()

    def _refresh_tree_list(self):
        current_tree = self.tree_list.currentItem().text() if self.tree_list.currentItem() else None
        self.tree_list.blockSignals(True)
        self.tree_list.clear()
        trees = self.storage.list_trees()
        if self.build:
            # trees with skill points spent come first (most invested first), the rest follow
            invested: dict[str, int] = {}
            levels = self.build.get("skill_levels", {})
            for s in self.storage.search_skills():
                lvl = int(levels.get(str(s["id"]), 0) or 0)
                if lvl > 0:
                    invested[s["tree_name"]] = invested.get(s["tree_name"], 0) + lvl
            trees = sorted(invested, key=lambda t: (-invested[t], t)) + \
                    [t for t in trees if t not in invested]
        for tree in trees:
            self.tree_list.addItem(QListWidgetItem(tree))
        self.tree_list.blockSignals(False)
        
        if current_tree:
            items = self.tree_list.findItems(current_tree, Qt.MatchFlag.MatchExactly)
            if items:
                self.tree_list.setCurrentItem(items[0])
                return
        if self.tree_list.count():
            self.tree_list.setCurrentRow(0)

    def on_tree_selected(self, tree_name: str):
        if not tree_name: return
        self._current_tree = tree_name
        self.tree_title.setText(tree_name)
        self._current_skills = self.storage.search_skills(tree=tree_name)
        self._detail_skill_id = None
        self.edit_skill_btn.setEnabled(False)
        self.delete_skill_btn.setEnabled(False)
        self.detail_name.setText("No skill selected")
        self.skill_description.clear()
        self._loading = True; self.detail_level.setValue(0); self._loading = False
        self.detail_level.setEnabled(False)
        if not self.build:
            # view only: show the tree without levels
            self.tree_view.set_tree(self._current_skills, self.layouts.get(tree_name), {})
            self.planner_warn_label.setText("")
            return
        self.tree_view.set_tree(self._current_skills, self.layouts.get(tree_name), self._levels_by_id())
        self.refresh_warnings()

    def _levels_by_id(self) -> dict[int, int]:
        if not self.build: return {}
        return {int(k): int(v) for k, v in self.build['skill_levels'].items()}

    def _levels_by_name(self) -> dict[str, int]:
        return {s['name']: int(self.build['skill_levels'].get(str(s['id']), 0)) for s in self._current_skills} if self.build else {}

    def refresh_warnings(self):
        layout = self.layouts.get(self._current_tree or "")
        if not self.build or not layout:
            self.planner_warn_label.setText(""); return
        warnings = prerequisite_warnings(layout, self._levels_by_name())
        self.planner_warn_label.setText(("⚠ Prerequisite warnings (not blocking): " + " · ".join(warnings)) if warnings else "")

    def on_skill_level_changed(self, skill_id: int, level: int):
        if self._loading or not self.build: return
        level = clamp_skill_level(level)
        key = str(skill_id)
        if level: self.build['skill_levels'][key] = level
        else: self.build['skill_levels'].pop(key, None)
        self.tree_view.set_level(skill_id, level)
        if skill_id == self._detail_skill_id:
            self._loading = True; self.detail_level.setValue(level); self._loading = False
        self.persist_silently()
        self.update_summaries()
        self.refresh_warnings()

    def on_detail_level_changed(self, level: int):
        if self._loading or self._detail_skill_id is None: return
        self.on_skill_level_changed(self._detail_skill_id, level)

    def show_selected_skill(self, skill_id: int):
        skill = self.storage.get_skill(skill_id)
        if not skill: return
        self._detail_skill_id = skill_id
        self.edit_skill_btn.setEnabled(True)
        self.delete_skill_btn.setEnabled(True)
        self.detail_name.setText(skill['name'])
        self._loading = True
        self.detail_level.setValue(int(self.build['skill_levels'].get(str(skill_id), 0)) if self.build else 0)
        self._loading = False
        self.detail_level.setEnabled(self.build is not None)
        reqs = json.loads(skill['captured_requirements_json'])
        review = json.loads(skill['review_json'])

        html = f"<h3>{skill['name']}</h3>"
        html += f"<p><b>Tree:</b> {skill['tree_name']} &nbsp; <b>MP:</b> {skill['mp_cost'] if skill['mp_cost'] is not None else 'Not captured'} &nbsp; <b>Type:</b> {'Passive' if skill['passive'] else 'Active / not marked passive'}</p>"
        html += f"<p><b>Weapon information captured:</b> {', '.join(json.loads(skill['weapons_json'])) or skill['weapon_text'] or 'Not clear in capture'}</p>"
        html += f"<p>{(skill['description'] or 'No readable description was captured.').replace(chr(10), '<br>')}</p>"
        layout = self.layouts.get(skill['tree_name'])
        if layout and skill['name'] in layout.nodes:
            links = describe_links(layout, skill['name'], self._levels_by_name())
            html += "<p><b>Unlocked by:</b> " + ("; ".join(links['requires']) if links['requires'] else "nothing found (start of a chain)") + "</p>"
            if links['leads_to']:
                html += "<p><b>Leads to:</b> " + ", ".join(links['leads_to']) + f"</p>"
            html += (f"<p style='color:#9aa5b5'>Links come from the tree screenshots, the in-game minimap and OCR'd tooltips. "
                     f"“Confirmed” means at least two of those agree; “UNVERIFIED” means only one source saw it. "
                     f"Where no level was read, the project rule of Lv{DEFAULT_PREREQ_LEVEL} is assumed.</p>")
        elif layout:
            html += "<p><b>Tree position:</b> this skill was not found in the tree screenshots, so its place and prerequisites are unknown.</p>"
        if reqs: html += f"<p><b>OCR prerequisite text (not yet verified):</b> {reqs}</p>"
        if review: html += f"<p><b>Capture review flags:</b> {review}</p>"
        self.skill_description.setHtml(html)
        self.tree_view.select_skill(skill_id)

    # ------------------------------------------------------------------ skill editing
    def _reload_current_tree(self, select_skill_id: int | None = None):
        """Refresh skills + layouts from storage and redraw the current tree."""
        self.layouts = self._load_layouts()
        if self._current_tree:
            self._current_skills = self.storage.search_skills(tree=self._current_tree)
        else:
            self._current_skills = []
        self._refresh_tree_list()
        levels = self._levels_by_id() if self.build else {}
        self.tree_view.set_tree(self._current_skills, self.layouts.get(self._current_tree or ""),
                                levels, selected_id=select_skill_id)
        if select_skill_id is not None:
            self.show_selected_skill(select_skill_id)
        self.refresh_warnings()

    def on_edit_mode_toggled(self, on: bool):
        self.tree_view.set_edit_mode(on)

    def on_node_moved(self, skill_id: int, col: int, row: int):
        skill = self.storage.get_skill(skill_id)
        if not skill:
            return
        self.storage.set_node_position(skill['tree_key'], skill['name'], col, row)
        self.layouts = self._load_layouts()
        self.statusBar().showMessage(f"Moved {skill['name']} to column {col}, row {row}", 2500)

    def on_link_create_requested(self, parent_id: int, child_id: int):
        """Edit mode: Shift+click two skills to draw a prerequisite line parent → child."""
        parent = self.storage.get_skill(parent_id)
        child = self.storage.get_skill(child_id)
        if not parent or not child:
            return
        if parent['tree_key'] != child['tree_key']:
            QMessageBox.warning(self, "Different trees",
                                f"Prerequisites connect skills of one tree; '{parent['name']}' and "
                                f"'{child['name']}' are in different trees.")
            return
        level, ok = QInputDialog.getInt(self, "Draw prerequisite line",
                                        f"{parent['name']} → {child['name']}\nRequired parent level:",
                                        DEFAULT_PREREQ_LEVEL, 1, MAX_SKILL_LEVEL)
        if not ok:
            return
        layout = self.layouts.get(parent['tree_name'])
        route = "straight"
        if layout and parent['name'] in layout.nodes and child['name'] in layout.nodes:
            (pc, pr), (cc, cr) = layout.nodes[parent['name']], layout.nodes[child['name']]
            route = "straight" if (pc == cc or pr == cr) else "elbow"
        self.storage.upsert_link(parent['tree_key'], parent['name'], child['name'], status="confirmed",
                                 required_level=level, sources=["manual"], route=route)
        self.layouts = self._load_layouts()
        self.tree_view.refresh_links(self.layouts.get(parent['tree_name']))
        self.refresh_warnings()
        if self._detail_skill_id in (parent_id, child_id):
            self.show_selected_skill(self._detail_skill_id)
        self.statusBar().showMessage(f"Linked {parent['name']} → {child['name']} (Lv{level})", 3000)

    def on_link_remove_requested(self, parent_name: str, child_name: str):
        skill = next((s for s in self._current_skills if s['name'] in (parent_name, child_name)), None)
        if skill is None:
            return
        answer = QMessageBox.question(self, "Remove prerequisite line",
                                      f"Remove the link {parent_name} → {child_name}?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.storage.remove_link(skill['tree_key'], parent_name, child_name)
        self.layouts = self._load_layouts()
        self.tree_view.refresh_links(self.layouts.get(self._current_tree))
        self.refresh_warnings()
        if self._detail_skill_id is not None:
            self.show_selected_skill(self._detail_skill_id)
        self.statusBar().showMessage(f"Link removed: {parent_name} → {child_name}", 3000)

    def on_add_skill_tree(self):
        existing = set(self.storage.list_trees())
        dlg = SkillDialog(self, trees=[], title="Add skill tree", new_tree=True)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.values()
        tree_name = data["tree_name"].strip()
        if not tree_name:
            QMessageBox.warning(self, "Missing name", "Enter a name for the new skill tree.")
            return
        if tree_name in existing:
            QMessageBox.warning(self, "Tree exists", f"A skill tree named '{tree_name}' already exists.")
            return
        if not data["name"]:
            QMessageBox.warning(self, "Missing skill", "A tree is created with its first skill - enter a skill name.")
            return
        skill_id = self.storage.add_skill(data["tree_key"], tree_name, data["name"],
                                          mp_cost=data.get("mp_cost"), passive=data.get("passive"),
                                          weapon_text=data.get("weapon_text") or "",
                                          description=data.get("description") or "",
                                          col=data.get("col"), row=data.get("row"))
        self.layouts = self._load_layouts()
        self._current_tree = tree_name
        self._reload_current_tree(select_skill_id=skill_id)
        # jump the tree list to the new tree
        items = self.tree_list.findItems(tree_name, Qt.MatchFlag.MatchExactly)
        if items:
            self.tree_list.setCurrentItem(items[0])
        self.statusBar().showMessage(f"Skill tree created: {tree_name}", 3000)

    def on_add_skill(self):
        trees = self.storage.list_trees()
        dlg = SkillDialog(self, trees=trees, title="Add skill")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.values()
        tree_name = data.pop("tree_name")
        tree_key = data.pop("tree_key")
        links = data.pop("links")
        skill_id = self.storage.add_skill(tree_key, tree_name, data.pop("name"),
                                          mp_cost=data.get("mp_cost"), passive=data.get("passive"),
                                          weapon_text=data.get("weapon_text") or "",
                                          description=data.get("description") or "",
                                          col=data.get("col"), row=data.get("row"))
        name = self.storage.get_skill(skill_id)['name']
        for parent_name, level in links:
            self.storage.upsert_link(tree_key, parent_name, name, required_level=level, sources=["manual"])
        if tree_name != self._current_tree:
            self._current_tree = tree_name
            items = self.tree_list.findItems(tree_name, Qt.MatchFlag.MatchExactly)
            if items:
                self.tree_list.setCurrentItem(items[0])
        self._reload_current_tree(select_skill_id=skill_id)
        self.statusBar().showMessage(f"Skill added: {name}", 3000)

    def on_edit_skill(self):
        if self._detail_skill_id is None:
            QMessageBox.information(self, "No skill selected", "Click a skill in the tree first.")
            return
        skill = self.storage.get_skill(self._detail_skill_id)
        if not skill:
            return
        incoming = {l["parent_name"]: l for l in
                    self.storage.incoming_links(skill['tree_key'], skill['name'])}
        dlg = SkillDialog(self, trees=[t for _, t in self.storage.layout_trees_keys()] or [skill['tree_name']],
                          title="Edit skill", skill=skill, links=incoming,
                          tree_skills=self.storage.search_skills(tree=skill['tree_name']))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.values()
        tree_name = data.pop("tree_name")
        tree_key = data.pop("tree_key")
        links = data.pop("links")
        self.storage.update_skill(skill['id'], name=data.get("name"), mp_cost=data.get("mp_cost"),
                                  mark_mp_unknown=data.get("mp_unknown", False),
                                  passive=data.get("passive"), weapon_text=data.get("weapon_text"),
                                  description=data.get("description"),
                                  col=data.get("col"), row=data.get("row"), move_node=True)
        new_name = data.get("name") or skill['name']
        for parent_name, level in links:
            self.storage.upsert_link(skill['tree_key'], parent_name, new_name,
                                     required_level=level, sources=["manual"])
        self._reload_current_tree(select_skill_id=skill['id'])
        self.statusBar().showMessage("Skill updated", 3000)

    def on_delete_skill(self):
        if self._detail_skill_id is None:
            QMessageBox.information(self, "No skill selected", "Click a skill in the tree first.")
            return
        skill = self.storage.get_skill(self._detail_skill_id)
        if not skill:
            return
        links = self.storage.incoming_links(skill['tree_key'], skill['name'])
        layout = self.layouts.get(skill['tree_name'])
        n_leads = len(layout.children_of(skill['name'])) if layout else 0
        msg = (f"Delete '{skill['name']}' from {skill['tree_name']}?\n"
               f"Its tree position, {len(links)} incoming and {n_leads} outgoing prerequisite link(s) "
               f"and any invested levels in builds are removed. This cannot be undone.")
        answer = QMessageBox.question(self, "Delete skill", msg)
        if answer == QMessageBox.StandardButton.Yes:
            self.storage.delete_skill(skill['id'])
            self._detail_skill_id = None
            self.detail_name.setText("No skill selected")
            self.edit_skill_btn.setEnabled(False)
            self.delete_skill_btn.setEnabled(False)
            self._reload_current_tree()
            self.statusBar().showMessage(f"Skill deleted: {skill['name']}", 3000)

    def _skill_name_by_id(self, skill_id: int) -> str | None:
        s = self.storage.get_skill(skill_id)
        return s['name'] if s else None

    def on_basic_changed(self, *_):
        if self._loading or not self.build: return
        self.build['name'] = self.build_name.text().strip() or "Untitled build"
        self.build['character_name'] = self.character_name.text()
        self.build['available_skill_points'] = self.available_sp.value()
        self.build['available_stat_points'] = self.available_stat.value()
        self.build['notes'] = self.notes.toPlainText()
        self.build_title.setText(self.build['name']); self.persist_silently(); self.update_summaries()

    def on_status_changed(self, status):
        if self._loading or not self.build: return
        self.build['status'] = status; self.persist_silently(); self.refresh_build_list(select_id=self.build['id'])

    def on_stat_changed(self, *_):
        if self._loading or not self.build: return
        self.build['stat_allocations'] = {k: v.value() for k, v in self.stat_inputs.items()}
        self.persist_silently(); self.update_summaries()

    def persist_silently(self):
        if not self.build: return
        self.build['id'] = self.storage.save_build(self.build)
        self.statusBar().showMessage("Saved locally", 1800)

    def save_current(self):
        if not self.build:
            QMessageBox.information(self, "No build selected", "Create or select a build first."); return
        self.persist_silently(); self.refresh_build_list(select_id=self.build['id'])
        self.statusBar().showMessage("Build saved", 3000)

    def update_summaries(self):
        if not self.build:
            self.summary.setText("Skill points: —     Stat points: —")
            self.stat_summary.setText("Stat points: —")
            self.planner_sp_label.setText("Skill Points: —")
            return
        sp = skill_point_summary(self.build['available_skill_points'], self.build['skill_levels'])
        st = stat_point_summary(self.build['available_stat_points'], self.build['stat_allocations'])
        
        # Update Overview Tab
        self.summary.setText(f"Skill points   Available: {sp['available']}     Spent: {sp['spent']}     Remaining: {sp['remaining']}" + ("  ⚠ OVER BUDGET" if sp['over_budget'] else ""))
        self.stat_summary.setText(f"Stat points   Available: {st['available']}     Spent: {st['spent']}     Remaining: {st['remaining']}" + ("  ⚠ OVER BUDGET" if st['over_budget'] else ""))
        
        # Update Skill Planner Tab
        over_budget_text = " ⚠ OVER BUDGET" if sp['over_budget'] else ""
        self.planner_sp_label.setText(f"Skill Points: {sp['spent']} spent / {sp['available']} available ({sp['remaining']} remaining){over_budget_text}")

    def delete_build(self):
        if not self.build: return
        answer = QMessageBox.question(self, "Delete build", f"Delete '{self.build['name']}'? This cannot be undone.")
        if answer == QMessageBox.StandardButton.Yes:
            bid = self.build['id']; self.storage.delete_build(bid); self.refresh_build_list()

    def closeEvent(self, event):
        self.storage.close(); event.accept()


def main():
    app = QApplication(sys.argv); app.setStyleSheet(APP_STYLE)
    window = MainWindow(); window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()