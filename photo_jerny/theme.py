from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPixmap, QPainter
from PyQt6.QtSvg import QSvgRenderer


ICONS = {
    "move": '<path d="m4 3 15 9-7 1-3 7z"/>',
    "hand": '<path d="M8 13V6a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-5a1.5 1.5 0 0 1 3 0v6-3a1.5 1.5 0 0 1 3 0v6a6 6 0 0 1-6 6h-1c-3 0-4-1-6-4l-3-4a1.5 1.5 0 0 1 2-2z"/>',
    "brush": '<path d="m10 14 8-10c1-1 3 0 2 2l-7 11zM10 14c-4-1-5 2-5 4l-2 2c5 1 9 0 10-3"/>',
    "eraser": '<path d="m3 13 8-9a2 2 0 0 1 3 0l6 5a2 2 0 0 1 0 3l-7 8H9l-6-5a1.5 1.5 0 0 1 0-2zM7 9l9 8m-3 3h8"/>',
    "crop": '<path d="M6 3v15h15M3 6h15v15"/>',
    "image": '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8" cy="9" r="1.5"/><path d="m3 17 5-4 3 2 5-5 5 5"/>',
    "paint": '<path d="m3 15 9-12 7 5-9 12H3zm4-5 7 5m6 2v5m-2-2h4"/>',
    "text": '<path d="M4 7V4h16v3M12 4v16m-4 0h8"/>',
    "rectangle": '<rect x="4" y="5" width="16" height="14" rx="2"/>',
    "ellipse": '<ellipse cx="12" cy="12" rx="8" ry="7"/>',
    "triangle": '<path d="m12 4 9 16H3z"/>',
    "diamond": '<path d="m12 3 9 9-9 9-9-9z"/>',
    "object": '<path stroke-dasharray="2 2" d="M3 3h18v18H3z"/><circle cx="12" cy="9" r="2"/><path d="M8 17v-1a4 3 0 0 1 8 0v1"/>',
    "cutout": '<path d="M3 4h18v16H3zM9 11a3 3 0 1 0 6 0 3 3 0 1 0-6 0zm-2 8c0-5 10-5 10 0"/>',
    "soft": '<circle cx="12" cy="12" r="8" stroke-dasharray="1 3"/><circle cx="12" cy="12" r="4"/>',
    "chisel": '<path d="m4 15 12-11 4 4L8 19zm0 0-1 5 5-1"/>',
    "stamp": '<path d="M4 20h16v-4H4zm4-4 2-5a4 4 0 1 1 4 0l2 5"/>',
    "open": '<path d="M3 18V5h6l3 3h8l-2 10zM3 18l3-7h15l-3 7"/>',
    "save": '<path d="M4 4h13l3 3v13H4zm3 0v6h10V4M8 20v-6h8v6"/>',
    "undo": '<path d="m8 5-5 5 5 5m-5-5h11a6 6 0 0 1 6 6v3"/>',
    "redo": '<path d="m16 5 5 5-5 5m5-5H10a6 6 0 0 0-6 6v3"/>',
    "import": '<path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/>',
    "export": '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "up": '<path d="m5 14 7-7 7 7"/>',
    "down": '<path d="m5 9 7 7 7-7"/>',
    "trash": '<path d="M4 6h16M9 6V3h6v3M6 6l1 14h10l1-14m-8 4v6m4-6v6"/>',
    "eye": '<path d="M2 12c3-5 6.5-7 10-7s7 2 10 7c-3 5-6.5 7-10 7s-7-2-10-7z"/><circle cx="12" cy="12" r="2.5"/>',
    "eyeoff": '<path d="M2 12c3-5 6.5-7 10-7s7 2 10 7c-3 5-6.5 7-10 7s-7-2-10-7zm2-8 16 16"/>',
    "lock": '<rect x="6" y="10" width="12" height="10" rx="2"/><path d="M9 10V7a3 3 0 1 1 6 0v3"/>',
    "unlock": '<rect x="6" y="10" width="12" height="10" rx="2"/><path d="M9 10V7a3 3 0 0 1 5-2"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "brand": '<path d="m3 18 6-10 3 4 3-7 6 13z"/><circle cx="6" cy="5" r="1"/>',
    "star": '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9z"/>',
    "star_fill": '<path fill="currentColor" d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9z"/>',
    "snap": '<path d="M4 4h16v16H4zM12 2v5m0 3v4m0 3v5M2 12h5m10 0h5"/>',
    "new": '<path d="M5 3h9l5 5v13H5zM14 3v5h5m-7 3v7m-3.5-3.5h7"/>',
    "folder": '<path d="M3 6h7l2 2h9v12H3z"/>',
    "exit": '<path d="M11 4H4v16h7m-2-8h12m-5-5 5 5-5 5"/>',
    "paste": '<rect x="5" y="5" width="14" height="16" rx="2"/><rect x="9" y="3" width="6" height="4" rx="1"/><path d="M8 12h8m-8 4h6"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 5V4H4v12h1"/>',
    "edit": '<path d="m4 16-1 5 5-1L21 7l-4-4zM14 6l4 4"/>',
    "fit": '<path d="M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.1"/>',
    "shadow": '<rect x="3" y="3" width="13" height="13" rx="3"/><path d="M20 8v9a3 3 0 0 1-3 3H8"/>',
}
_pixmaps = {}


def icon(name: str, size: int = 20, color: str = "#d6d8e8") -> QIcon:
    key = name, size, color
    if key not in _pixmaps:
        xml = (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
               f'stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
               f'{ICONS[name].replace("currentColor", color)}</svg>')
        renderer = QSvgRenderer(QByteArray(xml.encode("utf-8")))
        result = QIcon()
        for dpr in (1, 2, 3):
            pixels = size * dpr
            pix = QPixmap(pixels, pixels)
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            renderer.render(p, QRectF(0, 0, pixels, pixels))
            p.end()
            pix.setDevicePixelRatio(dpr)
            result.addPixmap(pix)
        _pixmaps[key] = result
    return _pixmaps[key]


STYLE = """
* { font-size: 13px; }
QWidget { color: #ececf6; }
QMainWindow, QDialog, QMessageBox, QMenuBar, QStatusBar { background: #1e202a; }
QMenuBar { padding: 3px 10px; border-bottom: 1px solid #313342; }
QMenuBar::item { padding: 5px 11px; background: transparent; border-radius: 4px; }
QMenuBar::item:selected, QMenu::item:selected { background: #3a3659; }
QMenu { background: #252735; border: 1px solid #424558; padding: 5px; }
QMenu::item { padding: 6px 24px 6px 10px; }
QMenu::item:disabled { color: #77798e; }
QMenu::separator { height: 1px; background: #3b3d4c; margin: 4px 6px; }
QFrame#header { background: #242634; border-bottom: 1px solid #343645; }
QFrame#rail { background: #20222d; border-right: 1px solid #343645; }
QFrame#context, QFrame#foot { background: #20222e; border-bottom: 1px solid #313342; }
QWidget#side, QWidget#panel, QWidget#panelBody { background: #242634; }
QLabel#brand { font-size: 20px; font-weight: 750; }
QLabel#tag, QLabel#overline { color: #b3aaff; font-size: 10px; font-weight: 700; }
QLabel#muted { color: #abb0c6; font-size: 11px; }
QLabel#panelTitle { font-size: 15px; font-weight: 700; }
QLabel#docTitle { font-weight: 700; }
QLabel#chip { color: #ccc6ff; background: #383450; padding: 4px 8px; border-radius: 5px; }
QFrame#cutoutProgress { background: #242634; border: 1px solid #625b82; border-radius: 10px; }
QFrame#cutoutProgress QLabel { color: #f1edff; font-weight: 700; }
QProgressBar#cutoutBar { background: #38344d; border: none; border-radius: 3px; }
QProgressBar#cutoutBar::chunk { background: #b0a5ff; border-radius: 3px; }
QLabel#logo { background: #7463ed; border-radius: 9px; }
QPushButton, QToolButton { background: #2e3040; border: 1px solid #43465b; border-radius: 6px; padding: 6px 10px; }
QToolButton#tool { background: transparent; border: 1px solid transparent; padding: 4px; }
QPushButton:hover, QToolButton:hover, QToolButton#tool:hover { background: #3a3c50; border-color: #5e6079; }
QToolButton#tool:checked { background: #3d365e; border-color: #8275ec; }
QPushButton:pressed, QToolButton:pressed { background: #4b456d; }
QPushButton:disabled, QToolButton:disabled { color: #72758a; background: #292b37; border-color: #383a4b; }
QPushButton#primary { background: #b0a5ff; color: #211a42; font-weight: 750; border-color: #c3baff; padding: 7px 13px; }
QPushButton#primary:hover { background: #c6bfff; }
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: #1d1f2b; border: 1px solid #44475d; border-radius: 5px; min-height: 21px; padding: 4px 6px; selection-background-color: #6656ce; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: #a093ff; }
QComboBox QAbstractItemView { background: #282a37; selection-background-color: #4b416e; }
QComboBox::drop-down { width: 23px; border-left: 1px solid #424459; }
QComboBox::down-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url("__ASSETS__/down.svg"); width: 11px; height: 11px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url("__ASSETS__/up.svg"); width: 11px; height: 11px; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button { width: 19px; border-left: 1px solid #44475d; background: #2e3040; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover { background: #474163; }
QListWidget { background: #20222e; border: 1px solid #353749; border-radius: 6px; outline: none; }
QTabWidget::pane { border: 0; border-top: 1px solid #3c3d4e; }
QTabBar::tab { color: #acb0c6; background: transparent; padding: 7px 12px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #e5e0ff; background: #2d2b41; border-bottom-color: #a396ff; }
QScrollArea { background: #242634; border: none; }
QScrollBar:vertical { background: #252735; width: 9px; }
QScrollBar::handle:vertical { background: #54576b; min-height: 22px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: #4a4d63; }
QSlider::handle:horizontal { background: #b0a5ff; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; }
QCheckBox { spacing: 7px; }
QSplitter::handle { background: #37394c; }
QStatusBar::item { border: 0; }
QToolTip { background: #242635; color: #f3f0ff; border: 1px solid #646783; padding: 4px; }
"""


def apply_theme(app) -> None:
    from PyQt6.QtGui import QColor, QPalette
    app.setStyle("Fusion")
    palette = QPalette()
    for role, tone in {
        QPalette.ColorRole.Window: "#242634", QPalette.ColorRole.WindowText: "#ededf6",
        QPalette.ColorRole.Base: "#1d1f2b", QPalette.ColorRole.AlternateBase: "#292b38",
        QPalette.ColorRole.Text: "#ededf6", QPalette.ColorRole.Button: "#2e3040",
        QPalette.ColorRole.ButtonText: "#ededf6", QPalette.ColorRole.Highlight: "#6d5cdd",
        QPalette.ColorRole.HighlightedText: "#ffffff", QPalette.ColorRole.PlaceholderText: "#9a9db2",
    }.items():
        palette.setColor(role, QColor(tone))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#777b92"))
    app.setPalette(palette)
    app.setStyleSheet(STYLE.replace("__ASSETS__", (Path(__file__).parent / "assets").resolve().as_posix()))
