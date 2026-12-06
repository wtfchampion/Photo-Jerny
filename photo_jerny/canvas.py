from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPolygonF, QTransform
from PyQt6.QtWidgets import QWidget

from .brushes import dab_image
from .engine import RASTER, Layer, Renderer, Scene, blank, draw_shape


class Canvas(QWidget):
    selected = pyqtSignal(str)
    committed = pyqtSignal(object)
    refreshed = pyqtSignal()
    zoomed = pyqtSignal(float)
    crop_ready = pyqtSignal(bool)
    shape_drawn = pyqtSignal(str, QRectF)
    object_box = pyqtSignal(object)
    selection_cleared = pyqtSignal()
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
        self.tool_rect = QRectF()
        self.shape_kind = "rectangle"
        self.selection_overlay: QImage | None = None
        self.brush_style = "solid"
        self.brush_tip: QImage | None = None
        self.stroke_dab: QImage | None = None
        self.stroke_layer: Layer | None = None
        self.eraser_point: QPointF | None = None
        self.dab_left = 0.0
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

    @staticmethod
    def can_erase(layer: Layer | None) -> bool:
        return bool(layer and layer.kind in RASTER and layer.visible and not layer.locked
                    and layer.image is not None and not layer.image.isNull())

    def set_brush_size(self, size: int) -> None:
        self.brush_size = size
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

    def set_selection_overlay(self, image: QImage | None):
        if image is None:
            self.selection_overlay = None
        else:
            thumb = image.scaled(1024, 1024, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation) if max(image.width(), image.height()) > 1024 else image
            self.selection_overlay = QImage(thumb)
            painter = QPainter(self.selection_overlay)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            painter.fillRect(self.selection_overlay.rect(), QColor(67, 236, 208, 105))
            painter.end()
        self.update()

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
        if self.tool == "object" and layer and self.selection_overlay is not None:
            p.save()
            p.setClipRect(doc)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.setWorldTransform(self.renderer.transform(layer) * view)
            p.drawImage(self.renderer.bounds(layer), self.selection_overlay)
            p.restore()
        if self.drag in ("shape", "object") and not self.tool_rect.isEmpty():
            p.save()
            p.setClipRect(doc)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor("#c1b6ff"), 1.2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(117, 96, 245, 58))
            draw_shape(p, self.shape_kind if self.drag == "shape" else "rectangle", view.mapRect(self.tool_rect))
            p.restore()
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
        if self.tool == "eraser" and not self.space and self.drag != "pan" and self.eraser_point is not None:
            if doc.contains(self.eraser_point) and self.can_erase(layer):
                radius = max(1., self.brush_size * self.scale / 2)
                p.setClipRect(doc)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setBrush(Qt.BrushStyle.NoBrush)
                for c, width in (("#1a1726", 3), ("#f7f3ff", 1)):
                    p.setPen(QPen(QColor(c), width))
                    p.drawEllipse(self.eraser_point, radius, radius)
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
            if self.tool in ("shape", "object"):
                if self.tool == "object":
                    if not layer or layer.kind not in RASTER or not layer.visible or layer.locked:
                        self.error.emit("Choose an unlocked, visible image layer first.")
                        return
                    self.selection_cleared.emit()
                self.drag = self.tool
                self.start_world = self.crop_point(pt)
                self.tool_rect = QRectF()
                self.update()
            elif self.tool == "crop":
                self.drag = "crop"
                self.start_world = self.crop_point(pt)
                self.crop_rect = QRectF()
                self.crop_ready.emit(False)
                self.update()
            elif self.tool in ("brush", "eraser") and self.bounds().contains(pt):
                if self.tool == "eraser" and not self.can_erase(layer):
                    self.error.emit("Select an unlocked, visible image or paint layer to erase.")
                    return
                if self.tool == "brush" and self.brush_style == "stamp" and self.brush_tip is None:
                    self.error.emit("Right-click or hold Brush and import a PNG brush tip first.")
                    return
                self.before = self.scene.copy()
                erasing = self.tool == "eraser"
                if erasing:
                    self.eraser_point = pos
                    if layer.image.format() != QImage.Format.Format_ARGB32_Premultiplied:
                        image = layer.image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
                        if image.isNull():
                            raise ValueError("Not enough memory to erase pixels from this layer.")
                        layer.image = image
                elif not layer or layer.kind != "paint" or layer.locked or not layer.visible:
                    layer = Layer("paint", "Paint strokes", image=blank(self.scene.width, self.scene.height))
                    self.scene.add(layer)
                self.drag = "stroke"
                self.stroke_layer = layer
                self.changed = not erasing
                self.stroke_dab = None
                self.dab_left = 0
                if self.tool == "brush" and self.brush_style != "solid":
                    self.stroke_dab = dab_image(self.brush_style, self.brush_size, self.brush_color, self.brush_tip)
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
        layer = self.stroke_layer
        if layer is None or layer is not self.scene.current() or layer.locked or not layer.visible:
            return
        transform = self.renderer.transform(layer)
        t, invertible = transform.inverted()
        if not invertible:
            return
        if self.tool == "eraser":
            radius = self.brush_size / 2 + 1
            stroke_bounds = QRectF(start, end).normalized().adjusted(-radius, -radius, radius, radius)
            if not stroke_bounds.intersects(self.bounds().intersected(transform.mapRect(QRectF(layer.image.rect())))):
                return
            # Draw in canvas coordinates, mapped back to pixels so rotated/scaled photos erase under the cursor.
            p = QPainter(layer.image)
            if not p.isActive():
                self.error.emit("Not enough memory to erase pixels from this layer.")
                return
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setWorldTransform(t)
            p.setClipRect(self.bounds())
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
            p.setPen(QPen(QColor("white"), self.brush_size, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            if start == end:
                p.drawPoint(start)
            else:
                p.drawLine(start, end)
            p.end()
            self.changed = True
            return
        a, b = t.map(start), t.map(end)
        p = QPainter(layer.image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.stroke_dab is not None:
            dab = self.stroke_dab
            spacing = max(1., self.brush_size * {"stamp": .45, "soft": .17, "chisel": .16}[self.brush_style])
            offset = QPointF(dab.width() / 2, dab.height() / 2)
            delta = b - a
            length = math.hypot(delta.x(), delta.y())
            if length == 0 and self.dab_left == 0:
                p.drawImage(a - offset, dab)
                self.dab_left = spacing
            elif length > 0:
                while self.dab_left <= length:
                    p.drawImage(a + delta * (self.dab_left / length) - offset, dab)
                    self.dab_left += spacing
                self.dab_left -= length
            p.end()
            return
        p.setPen(QPen(self.brush_color, self.brush_size, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if a == b:
            p.drawPoint(b)
        else:
            p.drawLine(a, b)
        p.end()

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self.tool == "eraser":
            self.eraser_point = pos
            self.update()
        if not self.drag:
            return
        pt = self.world(pos)
        layer = self.scene.current()
        if self.drag == "pan":
            self.fit_mode = False
            self.pan = self.old_pan + pos - self.start_screen
        elif self.drag in ("crop", "shape", "object"):
            rect = QRectF(self.start_world, self.crop_point(pt)).normalized()
            if self.drag == "crop":
                self.crop_rect = rect
            else:
                self.tool_rect = rect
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
        if mode != "pan" and event.button() != Qt.MouseButton.LeftButton:
            return
        self.drag = ""
        self.guides = (None, None)
        if mode == "stroke" and self.tool == "eraser":
            self.eraser_point = event.position()
            end = self.world(self.eraser_point)
            if self.last_world != end:
                self.stroke(self.last_world, end)
        elif mode == "crop":
            self.crop_ready.emit(not self.crop_rect.isEmpty())
        elif mode in ("shape", "object"):
            rect = QRectF(self.start_world, self.crop_point(self.world(event.position()))).normalized()
            self.tool_rect = QRectF()
            if not rect.isEmpty():
                if mode == "shape":
                    self.shape_drawn.emit(self.shape_kind, rect)
                else:
                    layer = self.scene.current()
                    if layer and layer.kind in RASTER:
                        t = self.renderer.transform(layer).inverted()[0]
                        local = t.mapRect(rect).intersected(self.renderer.bounds(layer)).toAlignedRect()
                        if not local.isEmpty():
                            self.object_box.emit((local.x(), local.y(), local.x() + local.width(), local.y() + local.height()))
                        else:
                            self.error.emit("Draw the selection box over the selected image.")
        if self.before is not None and self.changed:
            self.committed.emit(self.before)
        self.before = None
        self.changed = False
        self.stroke_dab = None
        self.stroke_layer = None
        self.update_cursor()
        self.update()

    def leaveEvent(self, event):
        self.eraser_point = None
        if self.tool == "eraser":
            self.update()
        super().leaveEvent(event)

    def cancel(self) -> bool:
        active = bool(self.drag or not self.crop_rect.isEmpty() or self.selection_overlay is not None)
        before, self.before = self.before, None
        if before is not None:
            self.scene.layers, self.scene.active = before.layers, before.active
        self.changed = False
        self.drag = ""
        self.stroke_dab = None
        self.stroke_layer = None
        self.eraser_point = None
        self.guides = (None, None)
        self.crop_rect = QRectF()
        self.tool_rect = QRectF()
        self.selection_cleared.emit()
        self.crop_ready.emit(False)
        if before is not None:
            self.refreshed.emit()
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
