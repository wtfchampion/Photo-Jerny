from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPolygonF, QTransform
from PyQt6.QtWidgets import QWidget

from .engine import Layer, Renderer, Scene, blank


class Canvas(QWidget):
    selected = pyqtSignal(str)
    committed = pyqtSignal(object)
    refreshed = pyqtSignal()
    zoomed = pyqtSignal(float)
    crop_ready = pyqtSignal(bool)
    error = pyqtSignal(str)

    def __init__(self, renderer: Renderer, parent=None):
        super().__init__(parent)
        self.renderer = renderer
        self.scene = Scene()
        self.tool = "move"
        self.scale = 1.0
        self.pan = QPointF()
        self.fit_mode = True
        self.space = False
        self.drag = ""
        self.before: Scene | None = None
        self.changed = False
        self.snap_enabled = False
        self.guides: tuple[float | None, float | None] = (None, None)
        self.crop_rect = QRectF()
        self.brush_size = 24
        self.brush_color = QColor("#a9a2ff")
        self.checker = QImage(24, 24, QImage.Format.Format_RGB32)
        self.checker.fill(QColor("#353742"))
        p = QPainter(self.checker)
        for x, y in ((0, 0), (12, 12)):
            p.fillRect(x, y, 12, 12, QColor("#2c2e38"))
        p.end()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(300, 260)
        self.update_cursor()

    def show_scene(self, scene: Scene, fit: bool = False) -> None:
        self.scene = scene
        self.crop_rect = QRectF()
        self.crop_ready.emit(False)
        if fit:
            self.fit()
        else:
            self.update()

    def view(self) -> QTransform:
        t = QTransform()
        c = QPointF(self.width() / 2, self.height() / 2) + self.pan
        t.translate(c.x() - self.scene.width * self.scale / 2, c.y() - self.scene.height * self.scale / 2)
        t.scale(self.scale, self.scale)
        return t

    def world(self, pos: QPointF) -> QPointF:
        return self.view().inverted()[0].map(pos)

    def bounds(self) -> QRectF:
        return QRectF(0, 0, self.scene.width, self.scene.height)

    def fit(self) -> None:
        self.fit_mode = True
        self.pan = QPointF()
        self.scale = max(0.005, min(1.5, (self.width() - 76) / self.scene.width, (self.height() - 88) / self.scene.height))
        self.zoomed.emit(self.scale)
        self.update()

    def set_zoom(self, scale: float, point: QPointF | None = None) -> None:
        if point is None:
            point = QPointF(self.width() / 2, self.height() / 2)
        old_world = self.world(point)
        self.fit_mode = False
        self.scale = min(12.0, max(0.005, scale))
        self.pan += point - self.view().map(old_world)
        self.zoomed.emit(self.scale)
        self.update()

    def resizeEvent(self, event):
        if self.fit_mode:
            self.fit()
        super().resizeEvent(event)

    def set_tool(self, tool: str) -> None:
        if tool == self.tool:
            return
        self.cancel()
        self.tool = tool
        self.update_cursor()
        self.update()

    def update_cursor(self) -> None:
        key = "hand" if self.space else self.tool
        cursors = {"move": Qt.CursorShape.ArrowCursor, "hand": Qt.CursorShape.OpenHandCursor}
        self.setCursor(Qt.CursorShape.ClosedHandCursor if self.drag == "pan" else cursors.get(key, Qt.CursorShape.CrossCursor))

    def quad(self, layer: Layer) -> QPolygonF:
        rect = self.renderer.bounds(layer)
        t = self.renderer.transform(layer) * self.view()
        return t.map(QPolygonF([rect.topLeft(), rect.topRight(), rect.bottomRight(), rect.bottomLeft()]))

    def set_snap(self, enabled: bool) -> None:
        self.snap_enabled = enabled
        self.guides = (None, None)
        self.update()

    def snap_position(self, new: QPointF) -> QPointF:
        # Bounds at press time include rotation, scale and mirroring, not the shadow.
        rect = self.move_bounds.translated(new - self.old_pos)
        margin = 8 / self.scale

        def axis(anchors, targets):
            diff, guide = min(((target - anchor, target) for anchor, target in zip(anchors, targets)), key=lambda pair: abs(pair[0]))
            return (diff, guide) if abs(diff) <= margin else (0, None)

        dx, gx = axis((rect.left(), rect.center().x(), rect.right()), (0, self.scene.width / 2, self.scene.width))
        dy, gy = axis((rect.top(), rect.center().y(), rect.bottom()), (0, self.scene.height / 2, self.scene.height))
        self.guides = gx, gy
        return new + QPointF(dx, dy)

    def paintEvent(self, event):
        view = self.view()
        doc = view.mapRect(self.bounds())
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#171922"))
        p.fillRect(doc.adjusted(-2, -2, 2, 2), QColor("#4b4e61"))
        p.fillRect(doc, QBrush(self.checker))
        if self.scene.layers and doc.intersects(QRectF(self.rect())):
            dpr = self.devicePixelRatioF()
            frame = blank(math.ceil(self.width() * dpr), math.ceil(self.height() * dpr))
            frame.setDevicePixelRatio(dpr)
            fp = QPainter(frame)
            try:
                fp.setWorldTransform(view)
                self.renderer.paint(fp, self.scene)
            except (ValueError, MemoryError):
                # A large frame may fail under memory pressure. Keep the canvas responsive.
                pass
            finally:
                fp.end()
            p.drawImage(QPointF(), frame)
        if not self.scene.layers and doc.width() >= 190 and doc.height() >= 62:
            p.setPen(QColor("#f3f2ff"))
            p.drawText(doc, Qt.AlignmentFlag.AlignCenter, "Drop an image here to start")
        layer = self.scene.current()
        if self.tool == "move" and layer and layer.visible:
            try:
                quad = self.quad(layer)
            except (ValueError, MemoryError):
                quad = QPolygonF()
            pen = QPen(QColor("#a99eff"), 1.2)
            if layer.locked:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setClipRect(doc)
            p.drawPolygon(quad)
            if not layer.locked:
                p.setBrush(QColor("#f5f2ff"))
                for q in quad:
                    p.drawRect(QRectF(q.x() - 4, q.y() - 4, 8, 8))
            p.setClipping(False)
        gx, gy = self.guides
        if self.drag == "move" and (gx is not None or gy is not None):
            p.setPen(QPen(QColor("#4de6d0"), 1.2, Qt.PenStyle.DashLine))
            if gx is not None:
                x = view.map(QPointF(gx, 0)).x()
                p.drawLine(QPointF(x, doc.top()), QPointF(x, doc.bottom()))
            if gy is not None:
                y = view.map(QPointF(0, gy)).y()
                p.drawLine(QPointF(doc.left(), y), QPointF(doc.right(), y))
        if self.tool == "crop" and not self.crop_rect.isEmpty():
            r = view.mapRect(self.crop_rect)
            for shade in (
                QRectF(doc.left(), doc.top(), doc.width(), r.top() - doc.top()),
                QRectF(doc.left(), r.bottom(), doc.width(), doc.bottom() - r.bottom()),
                QRectF(doc.left(), r.top(), r.left() - doc.left(), r.height()),
                QRectF(r.right(), r.top(), doc.right() - r.right(), r.height()),
            ):
                p.fillRect(shade, QColor(0, 0, 0, 150))
            p.setPen(QPen(QColor("#ddd7ff"), 1, Qt.PenStyle.DashLine))
            p.drawRect(r)
        p.end()

    def hit(self, world: QPointF) -> Layer | None:
        if not self.bounds().contains(world):
            return None
        for layer in reversed(self.scene.layers):
            if not layer.visible or not layer.opacity:
                continue
            t, ok = self.renderer.transform(layer).inverted()
            if not ok:
                continue
            local = t.map(world)
            bounds = self.renderer.bounds(layer)
            if layer.kind == "text":
                view_scale = self.scale
                mx = 6 / (view_scale * layer.scale_x / 100)
                my = 6 / (view_scale * layer.scale_y / 100)
                if bounds.adjusted(-mx, -my, mx, my).contains(local):
                    return layer
            elif 0 <= local.x() < bounds.width() and 0 <= local.y() < bounds.height():
                if self.renderer.raster(layer).pixelColor(int(local.x()), int(local.y())).alpha() > 10:
                    return layer
        return None

    def crop_point(self, pt: QPointF) -> QPointF:
        return QPointF(round(max(0, min(self.scene.width, pt.x()))), round(max(0, min(self.scene.height, pt.y()))))

    def mousePressEvent(self, event):
        pos = event.position()
        if self.drag:
            return
        self.setFocus()
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and (self.space or self.tool == "hand")
        ):
            self.drag = "pan"
            self.start_screen, self.old_pan = pos, QPointF(self.pan)
            self.update_cursor()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pt = self.world(pos)
        layer = self.scene.current()
        try:
            if self.tool == "crop":
                self.drag = "crop"
                self.start_world = self.crop_point(pt)
                self.crop_rect = QRectF()
                self.crop_ready.emit(False)
                self.update()
            elif self.tool in ("brush", "eraser") and self.bounds().contains(pt):
                if self.tool == "eraser" and (not layer or layer.kind != "paint" or layer.locked or not layer.visible):
                    self.error.emit("Select an unlocked, visible paint layer to erase.")
                    return
                self.before = self.scene.copy()
                if layer is None or layer.kind != "paint" or layer.locked or not layer.visible:
                    layer = Layer("paint", "Paint strokes", image=blank(self.scene.width, self.scene.height))
                    self.scene.add(layer)
                self.drag = "stroke"
                self.changed = True
                self.last_world = pt
                self.stroke(pt, pt)
                self.update()
            elif self.tool == "move":
                if layer and layer.visible and not layer.locked and self.bounds().contains(pt):
                    for corner in self.quad(layer):
                        if math.hypot(corner.x() - pos.x(), corner.y() - pos.y()) <= 9:
                            self.before = self.scene.copy()
                            self.changed = False
                            self.drag = "scale"
                            self.anchor = QPointF(layer.x, layer.y) + self.renderer.bounds(layer).center()
                            self.start_world = pt
                            self.old_scale = layer.scale_x, layer.scale_y
                            return
                layer = self.hit(pt)
                if not layer:
                    self.selected.emit("")
                    return
                self.selected.emit(layer.uid)
                if not layer.locked:
                    self.before = self.scene.copy()
                    self.changed = False
                    self.drag = "move"
                    self.start_world = pt
                    self.old_pos = QPointF(layer.x, layer.y)
                    self.move_bounds = self.renderer.transform(layer).mapRect(self.renderer.bounds(layer))
        except (ValueError, MemoryError) as exc:
            self.cancel()
            self.error.emit(str(exc))

    def stroke(self, start: QPointF, end: QPointF) -> None:
        layer = self.scene.current()
        if not layer or layer.kind != "paint":
            return
        t = self.renderer.transform(layer).inverted()[0]
        a, b = t.map(start), t.map(end)
        p = QPainter(layer.image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.tool == "eraser":
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        c = QColor("white") if self.tool == "eraser" else self.brush_color
        p.setPen(QPen(c, self.brush_size, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if a == b:
            p.drawPoint(b)
        else:
            p.drawLine(a, b)
        p.end()

    def mouseMoveEvent(self, event):
        if not self.drag:
            return
        pos = event.position()
        pt = self.world(pos)
        layer = self.scene.current()
        if self.drag == "pan":
            self.fit_mode = False
            self.pan = self.old_pan + pos - self.start_screen
        elif self.drag == "crop":
            self.crop_rect = QRectF(self.start_world, self.crop_point(pt)).normalized()
        elif self.drag == "stroke":
            self.stroke(self.last_world, pt)
            self.last_world = pt
        elif self.drag == "move" and layer:
            new = self.old_pos + pt - self.start_world
            self.guides = (None, None)
            if self.snap_enabled and not event.modifiers() & Qt.KeyboardModifier.AltModifier:
                new = self.snap_position(new)
            x, y = (max(-1_000_000, min(1_000_000, v)) for v in (new.x(), new.y()))
            self.changed = (x, y) != (self.old_pos.x(), self.old_pos.y())
            layer.x, layer.y = x, y
        elif self.drag == "scale" and layer:
            length = math.hypot(self.start_world.x() - self.anchor.x(), self.start_world.y() - self.anchor.y())
            ratio = math.hypot(pt.x() - self.anchor.x(), pt.y() - self.anchor.y()) / max(1, length)
            x, y = (max(5, min(400, round(v * ratio))) for v in self.old_scale)
            self.changed = self.changed or (x, y) != (layer.scale_x, layer.scale_y)
            layer.scale_x, layer.scale_y = x, y
        self.update()

    def mouseReleaseEvent(self, event):
        if not self.drag or event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            return
        mode = self.drag
        self.drag = ""
        self.guides = (None, None)
        if mode == "crop":
            self.crop_ready.emit(not self.crop_rect.isEmpty())
        if self.before is not None and self.changed:
            self.committed.emit(self.before)
        self.before = None
        self.changed = False
        self.update_cursor()
        self.update()

    def cancel(self) -> bool:
        active = bool(self.drag or not self.crop_rect.isEmpty())
        if self.before is not None:
            self.scene.layers, self.scene.active = self.before.layers, self.before.active
            self.refreshed.emit()
        self.before = None
        self.changed = False
        self.drag = ""
        self.guides = (None, None)
        self.crop_rect = QRectF()
        self.crop_ready.emit(False)
        self.update_cursor()
        self.update()
        return active

    def wheelEvent(self, event):
        if not self.drag and event.angleDelta().y():
            self.set_zoom(self.scale * (1.18 ** (event.angleDelta().y() / 120)), event.position())
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self.space = True
            self.update_cursor()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self.space = False
            self.update_cursor()
        else:
            super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self.space = False
        self.update_cursor()
        super().focusOutEvent(event)
