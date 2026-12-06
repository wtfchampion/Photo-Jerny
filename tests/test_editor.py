"""Run with: python -m unittest discover -s tests -v"""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtCore import QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QContextMenuEvent, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMenu, QPushButton

from photo_jerny.dialogs import CANVAS_PRESETS, CanvasSizeOptions, ExportOptions
from photo_jerny.engine import Layer, Scene, blank, load_project, save_project
from photo_jerny.exporting import export_image
from photo_jerny.panels import MenuToolButton
from photo_jerny.theme import apply_theme
from photo_jerny.window import Editor


class EditorSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.editor = Editor(Path(self.temp.name))
        self.editor.show()
        self.app.processEvents()
        self.addCleanup(self.dispose_editor)

    def dispose_editor(self):
        popup = self.app.activePopupWidget()
        if popup:
            popup.close()
        if self.editor.job is not None:
            self.editor.job.wait()
            self.app.processEvents()
        self.editor.history.mark_saved()
        self.editor.close()
        self.editor.deleteLater()
        QTest.qWait(10)

    def open_context(self, tool):
        b = self.editor.tool_buttons[tool]
        self.assertIsInstance(b, MenuToolButton)
        pos = b.rect().center()
        QApplication.sendEvent(b, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, b.mapToGlobal(pos)))
        self.app.processEvents()
        popup = self.app.activePopupWidget()
        self.assertIsInstance(popup, QMenu)
        return popup

    def test_brush_right_click_and_shape_hold(self):
        e = self.editor
        b = e.tool_buttons["brush"]
        self.assertIn("Right-click or hold", b.toolTip())
        menu = self.open_context("brush")
        import_action = next(action for action in menu.actions() if action.text().startswith("Import PNG"))
        self.assertFalse(import_action.icon().isNull())
        soft_action = next(action for action in menu.actions() if action.text() == "Soft airbrush")
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(soft_action).center())
        self.assertEqual(e.canvas.brush_style, "soft")
        self.assertEqual(e.canvas.tool, "brush")
        self.app.processEvents()
        shape_button = e.tool_buttons["shape"]
        center = shape_button.rect().center()
        QTest.mousePress(shape_button, Qt.MouseButton.LeftButton, pos=center)
        QTest.qWait(shape_button.hold.interval() + 100)
        popup = self.app.activePopupWidget()
        self.assertIsInstance(popup, QMenu)
        self.assertIn("Star", [action.text() for action in popup.actions()])
        QTest.mouseRelease(shape_button, Qt.MouseButton.LeftButton, pos=center)
        self.assertEqual(e.canvas.tool, "brush")
        popup.close()
        QTest.mouseClick(shape_button, Qt.MouseButton.LeftButton, pos=center)
        self.assertEqual(e.canvas.tool, "shape")

    def test_eraser_on_transformed_photo_and_undo(self):
        e = self.editor
        eraser = e.tool_buttons["eraser"]
        self.assertFalse(eraser.isEnabled())
        base = blank(340, 240)
        base.fill(QColor("blue"))
        photo = blank(160, 120)
        photo.fill(QColor("red"))
        bottom = Layer("image", "Base", image=base)
        top = Layer("image", "Photo", image=photo, x=90, y=60, angle=28, flip_x=True, scale_x=135, scale_y=75)
        text = Layer("text", "Text")
        e.install_scene(Scene(340, 240, [bottom, top, text], text.uid))
        self.assertFalse(eraser.isEnabled())
        e.select(top.uid)
        self.assertTrue(eraser.isEnabled())
        self.assertTrue(e.actions["tool_eraser"].isEnabled())
        QTest.mouseClick(eraser, Qt.MouseButton.LeftButton)
        self.assertEqual(e.canvas.tool, "eraser")
        from_image = e.renderer.transform(top) * e.canvas.view()
        a = from_image.map(QPointF(55, 60)).toPoint()
        b = from_image.map(QPointF(105, 60)).toPoint()
        QTest.mousePress(e.canvas, Qt.MouseButton.LeftButton, pos=a)
        QTest.mouseMove(e.canvas, b)
        QTest.mouseRelease(e.canvas, Qt.MouseButton.LeftButton, pos=b)
        self.assertEqual(top.image.pixelColor(80, 60).alpha(), 0)
        self.assertEqual(top.image.pixelColor(12, 12).alpha(), 255)
        self.assertEqual(bottom.image.pixelColor(170, 120), QColor("blue"))
        self.assertEqual(len(e.scene.layers), 3)
        self.assertEqual(len(e.history.previous), 1)
        e.step_history(False)
        self.assertEqual(e.scene.current().image.pixelColor(80, 60).alpha(), 255)
        e.step_history(True)
        self.assertEqual(e.scene.current().image.pixelColor(80, 60).alpha(), 0)
        e.toggle_layer(top.uid, "locked")
        self.assertFalse(eraser.isEnabled())
        self.assertEqual(e.canvas.tool, "move")
        e.toggle_layer(top.uid, "locked")
        e.toggle_layer(top.uid, "visible")
        self.assertFalse(eraser.isEnabled())

    def test_presets_and_right_side_import(self):
        e = self.editor
        d = CanvasSizeOptions(e, "Canvas size", 1280, 800)
        self.assertEqual(d.preset.currentText(), "Custom")
        for i, (name, w, h) in enumerate(CANVAS_PRESETS, 1):
            with self.subTest(preset=name):
                d.preset.setCurrentIndex(i)
                self.assertEqual(d.values(), (w, h))
                self.assertTrue(d.ok.isEnabled())
        d.width_spin.setValue(1234)
        self.assertEqual(d.preset.currentText(), "Custom")
        d.width_spin.setValue(8192)
        d.height_spin.setValue(8192)
        self.assertFalse(d.ok.isEnabled())
        rail = e.findChild(type(e.tool_buttons["move"].parent()), "rail")
        tooltips = [b.toolTip() for b in rail.findChildren(type(e.tool_buttons["move"]))]
        self.assertFalse(any("Place images" in tip for tip in tooltips))
        self.assertTrue(any(b.text() == "Add images" for b in e.findChildren(QPushButton)))
        self.assertTrue(e.actions["import"].isEnabled())

    def wait_for_cutout(self):
        e = self.editor
        for _ in range(250):
            if e.job is None:
                break
            QTest.qWait(20)
        self.assertIsNone(e.job)
        self.assertFalse(e.cutout_progress.isVisible())

    def test_cutout_progress_success_and_exports(self):
        e = self.editor
        img = blank(360, 240)
        img.fill(QColor("#ced7e0"))
        p = QPainter(img)
        p.fillRect(QRect(100, 55, 160, 130), QColor("#bd3344"))
        p.end()
        layer = Layer("image", "Subject sample", image=img)
        e.install_scene(Scene(360, 240, [layer], layer.uid))
        e.remove_background()
        self.assertTrue(e.cutout_progress.isVisible())
        self.assertEqual(e.cutout_bar.minimum(), e.cutout_bar.maximum())
        self.assertIn("Removing background", e.cutout_message.text())
        self.assertGreater(e.cutout_progress.geometry().center().y(), e.canvas.height() / 2)
        self.wait_for_cutout()
        self.assertEqual(len(e.scene.layers), 2)
        self.assertFalse(layer.visible)
        self.assertEqual(e.scene.current().image.pixelColor(180, 120).alpha(), 255)
        self.assertEqual(e.scene.current().image.pixelColor(10, 10).alpha(), 0)
        project = Path(self.temp.name) / "sample.pjerny"
        save_project(project, e.scene)
        restored = load_project(project, e.renderer)
        self.assertEqual(restored.current().image.pixelColor(10, 10).alpha(), 0)
        self.assertEqual(len(restored.layers), 2)
        dialog = ExportOptions(e, "ICO")
        self.assertEqual(dialog.values()[0], "ICO")
        rendered = e.renderer.render(restored)
        for fmt, suffix in (("PNG", ".png"), ("ICO", ".ico")):
            with self.subTest(export=fmt):
                path = Path(self.temp.name) / ("sample" + suffix)
                export_image(path, rendered, fmt)
                with Image.open(path) as image:
                    self.assertEqual(image.format, fmt)
                    if fmt == "ICO":
                        self.assertIn((256, 256), image.ico.sizes())
                        self.assertIn((16, 16), image.ico.sizes())
                    else:
                        self.assertEqual(image.getpixel((10, 10))[3], 0)

    def test_cutout_progress_hides_on_error(self):
        e = self.editor
        messages = []
        e.warn = lambda title, error: messages.append((title, str(error)))
        layer = Layer("image", "Too small", image=blank(4, 4))
        e.install_scene(Scene(80, 80, [layer], layer.uid))
        e.remove_background()
        self.assertTrue(e.cutout_progress.isVisible())
        self.wait_for_cutout()
        self.assertIn("too small", messages[0][1])
        self.assertTrue(layer.visible)


if __name__ == "__main__":
    unittest.main()
