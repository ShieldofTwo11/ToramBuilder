"""Graphical skill-tree view: skills laid out on the in-game grid with prerequisite connectors.

Drawing only. All layout and prerequisite rules live in core/tree_layout.py. Skill "icons" are neutral
placeholder circles (initials only) - no Toram artwork is used.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsObject, QGraphicsPathItem, QGraphicsScene,
                               QGraphicsSimpleTextItem, QGraphicsView)

from core.rules import MAX_SKILL_LEVEL
from core.tree_layout import TreeLayout, link_satisfied, skill_state

CELL_X = 160          # pixels per grid column
CELL_Y = 64           # pixels per grid row (rows are half-steps of the in-game grid)
RADIUS = 26
PAD = 90

C_BG_ACTIVE = QColor("#2b4468")
C_BG_PASSIVE = QColor("#34304f")
C_RING_IDLE = QColor("#5a6a86")
C_RING_INVESTED = QColor("#6fb0ff")
C_RING_MAX = QColor("#f0c040")
C_RING_WARN = QColor("#e5604d")
C_LINE_OK = QColor("#6fb0ff")
C_LINE_OFF = QColor("#47536a")
C_LINE_UNVERIFIED = QColor("#d9a441")


def _initials(name: str) -> str:
    words = [w for w in name.replace(":", " ").replace("-", " ").split() if w]
    if not words:
        return "?"
    return (words[0][0] + words[1][0]).upper() if len(words) > 1 else words[0][:2].capitalize()


class SkillNode(QGraphicsObject):
    """One skill: placeholder icon circle, level pill (- N/10 +) above it, name below it."""
    clicked = Signal(int)
    levelEdited = Signal(int, int)
    dragMoved = Signal(int, int, int)    # skill id, col, row (after grid snapping)

    PILL_W, PILL_H = 76, 18

    def __init__(self, skill: dict, level: int):
        super().__init__()
        self.skill = skill
        self.level = level
        self.state = "root"
        self.selected_flag = False
        self.grid = (0, 0)                # grid cell this node currently sits on
        self._press_pos = None
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setZValue(2)
        self.setToolTip(f"{skill['name']}  (click for details; use - / + to change the level)")

    def boundingRect(self) -> QRectF:
        return QRectF(-80, -RADIUS - 28, 160, RADIUS * 2 + 28 + 54)

    def _pill_rect(self) -> QRectF:
        return QRectF(-self.PILL_W / 2, -RADIUS - 24, self.PILL_W, self.PILL_H)

    def set_level(self, level: int):
        self.level = level
        self.update()

    def set_state(self, state: str):
        self.state = state
        self.update()

    def set_selected(self, flag: bool):
        self.selected_flag = flag
        self.update()

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        invested = self.level > 0
        warn = invested and self.state == "locked"
        ring = C_RING_WARN if warn else C_RING_MAX if self.level >= MAX_SKILL_LEVEL else C_RING_INVESTED if invested else C_RING_IDLE
        fill = C_BG_PASSIVE if self.skill.get("passive") else C_BG_ACTIVE
        if not invested:
            fill = fill.darker(150)
        if self.selected_flag:
            p.setPen(QPen(QColor("#ffffff"), 2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 0), RADIUS + 6, RADIUS + 6)
        p.setPen(QPen(ring, 3))
        p.setBrush(QBrush(fill))
        p.drawEllipse(QPointF(0, 0), RADIUS, RADIUS)
        f = QFont(); f.setBold(True); f.setPointSize(11); p.setFont(f)
        p.setPen(QColor("#e7eaf0") if invested else QColor("#8d99ad"))
        p.drawText(QRectF(-RADIUS, -RADIUS, RADIUS * 2, RADIUS * 2), int(Qt.AlignmentFlag.AlignCenter.value), _initials(self.skill["name"]))

        # level pill:  [ -   3/10   + ]
        pr = self._pill_rect()
        p.setPen(QPen(ring.darker(130), 1))
        p.setBrush(QBrush(QColor("#171b24")))
        p.drawRoundedRect(pr, 8, 8)
        f2 = QFont(); f2.setPointSize(8); f2.setBold(True); p.setFont(f2)
        p.setPen(QColor("#e7eaf0"))
        p.drawText(QRectF(pr.left(), pr.top(), 22, pr.height()), int(Qt.AlignmentFlag.AlignCenter.value), "−")
        p.drawText(QRectF(pr.right() - 22, pr.top(), 22, pr.height()), int(Qt.AlignmentFlag.AlignCenter.value), "+")
        p.setPen(QColor("#f0c040") if self.level >= MAX_SKILL_LEVEL else QColor("#e7eaf0"))
        p.drawText(QRectF(pr.left() + 22, pr.top(), pr.width() - 44, pr.height()), Qt.AlignmentFlag.AlignCenter,
                   f"{self.level}/{MAX_SKILL_LEVEL}")

        # name
        f3 = QFont(); f3.setPointSize(8); p.setFont(f3)
        p.setPen(QColor("#e7eaf0") if invested else QColor("#aab4c4"))
        p.drawText(QRectF(-78, RADIUS + 4, 156, 40), int(Qt.AlignmentFlag.AlignHCenter.value) | int(Qt.AlignmentFlag.AlignTop.value) | int(Qt.TextFlag.TextWordWrap.value),
                   self.skill["name"])

    def mousePressEvent(self, event):
        pos = event.pos()
        pr = self._pill_rect()
        if event.button() == Qt.MouseButton.LeftButton and pr.contains(pos):
            step = 5 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            if pos.x() < pr.left() + 24:
                self.levelEdited.emit(self.skill["id"], max(0, self.level - step))
            elif pos.x() > pr.right() - 24:
                self.levelEdited.emit(self.skill["id"], min(MAX_SKILL_LEVEL, self.level + step))
            self.clicked.emit(self.skill["id"])
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and (self.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable):
            self._press_pos = QPointF(self.pos())          # let Qt start the drag
            super().mousePressEvent(event)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.skill["id"])
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        movable = self.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable
        if event.button() == Qt.MouseButton.LeftButton and movable and self._press_pos is not None:
            moved = (self.pos() - self._press_pos).manhattanLength() > 2
            super().mouseReleaseEvent(event)
            self._press_pos = None
            if moved:
                col = max(0, int(round((self.pos().x() - PAD) / CELL_X)))
                row = max(0, int(round((self.pos().y() - PAD) / CELL_Y)))
                self.setPos(PAD + col * CELL_X, PAD + row * CELL_Y)   # snap to the grid
                if (col, row) != self.grid:
                    self.grid = (col, row)
                    self.dragMoved.emit(self.skill["id"], col, row)
            else:
                self.clicked.emit(self.skill["id"])                   # a click, not a drag
            event.accept()
            return
        super().mouseReleaseEvent(event)


class LinkItem(QGraphicsPathItem):
    """One prerequisite connector; remembers the pair so edit mode can remove it."""

    def __init__(self, path: QPainterPath, parent_name: str, child_name: str):
        super().__init__(path)
        self.parent_name = parent_name
        self.child_name = child_name


class SkillTreeView(QGraphicsView):
    skillClicked = Signal(int)
    levelEdited = Signal(int, int)       # skill id, new level
    nodeMoved = Signal(int, int, int)    # skill id, col, row (edit mode drag, grid-snapped)
    linkCreateRequested = Signal(int, int)   # parent skill id, child skill id (edit mode)
    linkRemoveRequested = Signal(str, str)   # parent name, child name (edit mode, click on a line)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QBrush(QColor("#141821")))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._nodes: dict[str, SkillNode] = {}
        self._by_id: dict[int, SkillNode] = {}
        self._links: list[tuple[LinkItem, object]] = []
        self._layout: TreeLayout | None = None
        self._levels: dict[str, int] = {}
        self._selected_id: int | None = None
        self._user_zoomed = False
        self._edit_mode = False
        self._link_pick: SkillNode | None = None

    # ------------------------------------------------------------------ public API
    def set_edit_mode(self, on: bool):
        """Edit mode: skill circles can be dragged (they snap to the grid and report nodeMoved),
        Shift+click two skills to draw a prerequisite line, click a line to remove it."""
        self._edit_mode = on
        for node in self._by_id.values():
            node.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, on)
            node.setCursor(Qt.CursorShape.SizeAllCursor if on else Qt.CursorShape.PointingHandCursor)
        for item, _ in self._links:
            item.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.PointingHandCursor)
        self._clear_link_pick()

    def refresh_links(self, layout: TreeLayout | None):
        """Redraw only the connector lines (keeps zoom/pan/selection) from the given layout and
        the current node positions."""
        self._layout = layout
        for item, _ in self._links:
            self._scene.removeItem(item)
        self._links.clear()
        self._draw_links()
        self._refresh_states()
        self._clear_link_pick()

    def _draw_links(self):
        if not self._layout:
            return
        for link in self._layout.links:
            if link.parent not in self._nodes or link.child not in self._nodes:
                continue
            item = self._make_link_item(link)
            self._scene.addItem(item)
            self._links.append((item, link))

    def _make_link_item(self, link) -> LinkItem:
        path = QPainterPath()
        pts = [QPointF(PAD + c * CELL_X, PAD + r * CELL_Y) for c, r in self._layout.polyline(link)]
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        item = LinkItem(path, link.parent, link.child)
        item.setZValue(1)
        item.setCursor(Qt.CursorShape.CrossCursor if self._edit_mode else Qt.CursorShape.PointingHandCursor)
        item.setToolTip(f"{link.parent} → {link.child}   needs Lv{link.needed}   "
                        f"[{'confirmed' if link.status == 'confirmed' else 'UNVERIFIED'}: {', '.join(link.sources)}]"
                        + ("   (edit mode: click to remove)" if self._edit_mode else ""))
        return item

    def _clear_link_pick(self):
        if self._link_pick is not None:
            self._link_pick.set_selected(False)
            self._link_pick = None

    def _handle_link_pick(self, node: SkillNode):
        """Shift+click in edit mode: first pick is the parent, second completes the line."""
        if self._link_pick is None:
            self._link_pick = node
            node.set_selected(True)
            return
        parent, child = self._link_pick, node
        self._clear_link_pick()
        if parent is child:
            return
        self.linkCreateRequested.emit(parent.skill["id"], child.skill["id"])

    def mousePressEvent(self, event):
        if self._edit_mode and event.button() == Qt.MouseButton.LeftButton:
            item = self.itemAt(event.position().toPoint())
            if isinstance(item, LinkItem):
                self.linkRemoveRequested.emit(item.parent_name, item.child_name)
                event.accept()
                return
            if isinstance(item, SkillNode) and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                local = self.mapToScene(event.position().toPoint()) - item.pos()
                if not item._pill_rect().contains(local):     # keep Shift+click on the pill = +5
                    self._handle_link_pick(item)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self._link_pick is not None:
            self._clear_link_pick()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_node_drag_moved(self, skill_id: int, col: int, row: int):
        node = self._by_id.get(skill_id)
        if node is not None and self._layout is not None and node.skill["name"] in self._layout.nodes:
            self._layout.nodes[node.skill["name"]] = (float(col), float(row))
            self.refresh_links(self._layout)
        self.nodeMoved.emit(skill_id, col, row)

    def set_tree(self, skills: list[dict], layout: TreeLayout | None, levels_by_id: dict[int, int], selected_id: int | None = None):
        self._scene.clear()
        self._nodes.clear(); self._by_id.clear(); self._links.clear()
        self._layout = layout
        self._user_zoomed = False
        positions: dict[str, QPointF] = {}
        unplaced: list[dict] = []
        for s in skills:
            if layout and s["name"] in layout.nodes:
                c, r = layout.nodes[s["name"]]
                positions[s["name"]] = QPointF(PAD + c * CELL_X, PAD + r * CELL_Y)
            else:
                unplaced.append(s)

        if layout:
            for link in layout.links:
                if link.parent not in positions or link.child not in positions:
                    continue
                item = self._make_link_item(link)
                self._scene.addItem(item)
                self._links.append((item, link))

        max_y = max((p.y() for p in positions.values()), default=PAD)
        if unplaced:
            y0 = max_y + 110 if positions else PAD
            note = QGraphicsSimpleTextItem("Skills captured but not found in the tree screenshots (position unknown)" if positions
                                           else "No tree layout captured for this tree")
            note.setBrush(QBrush(QColor("#9aa5b5"))); note.setPos(PAD - 60, y0 - 62)
            self._scene.addItem(note)
            for i, s in enumerate(unplaced):
                positions[s["name"]] = QPointF(PAD + (i % 5) * CELL_X, y0 + (i // 5) * 130)

        for s in skills:
            node = SkillNode(s, int(levels_by_id.get(s["id"], 0)))
            node.setPos(positions[s["name"]])
            p = positions[s["name"]]
            node.grid = (int(round((p.x() - PAD) / CELL_X)), int(round((p.y() - PAD) / CELL_Y)))
            if self._edit_mode:
                node.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
                node.setCursor(Qt.CursorShape.SizeAllCursor)
            node.clicked.connect(self._on_clicked)
            node.levelEdited.connect(self.levelEdited)
            node.dragMoved.connect(self._on_node_drag_moved)
            self._scene.addItem(node)
            self._nodes[s["name"]] = node
            self._by_id[s["id"]] = node
        self._levels = {s["name"]: int(levels_by_id.get(s["id"], 0)) for s in skills}
        self._refresh_states()
        self._select(selected_id, emit=False)
        rect = self._scene.itemsBoundingRect().adjusted(-40, -40, 40, 40)
        self._scene.setSceneRect(rect)
        self._fit()

    def set_level(self, skill_id: int, level: int):
        node = self._by_id.get(skill_id)
        if not node:
            return
        node.set_level(level)
        self._levels[node.skill["name"]] = level
        self._refresh_states()

    def clear_tree(self):
        self._scene.clear(); self._nodes.clear(); self._by_id.clear(); self._links.clear()
        self._layout = None; self._link_pick = None

    def select_skill(self, skill_id: int):
        self._select(skill_id, emit=False)

    # ------------------------------------------------------------------ internals
    def _refresh_states(self):
        for name, node in self._nodes.items():
            node.set_state(skill_state(self._layout, name, self._levels) if self._layout and name in self._layout.nodes else "root")
        for item, link in self._links:
            ok = link_satisfied(link, self._levels)
            pen = QPen(C_LINE_OK if ok else C_LINE_OFF, 3 if link.status == "confirmed" else 2.5)
            if link.status != "confirmed":
                pen.setStyle(Qt.PenStyle.DashLine)
                if not ok:
                    pen.setColor(C_LINE_UNVERIFIED.darker(160))
                else:
                    pen.setColor(C_LINE_UNVERIFIED)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            item.setPen(pen)

    def _on_clicked(self, skill_id: int):
        self._select(skill_id, emit=True)

    def _select(self, skill_id: int | None, emit: bool):
        self._selected_id = skill_id
        for sid, node in self._by_id.items():
            node.set_selected(sid == skill_id)
        if emit and skill_id is not None:
            self.skillClicked.emit(skill_id)

    def _fit(self):
        self.resetTransform()
        r = self._scene.sceneRect()
        if r.isEmpty() or self.viewport().width() < 50:
            return
        self.fitInView(r, Qt.AspectRatioMode.KeepAspectRatio)
        if self.transform().m11() > 1.0:
            self.resetTransform()
        self.centerOn(r.center())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._user_zoomed:
            self._fit()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._user_zoomed:
            self._fit()

    def wheelEvent(self, event):
        """Mouse wheel zooms toward the cursor (hold Shift to scroll instead)."""
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            super().wheelEvent(event)
            return
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        new = self.transform().m11() * factor
        if 0.2 <= new <= 3.0:
            self.scale(factor, factor)
            self._user_zoomed = True
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self._user_zoomed = False
        self._fit()
