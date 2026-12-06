from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

from photo_jerny import __version__
from photo_jerny.theme import apply_theme
from photo_jerny.window import Editor
from photo_jerny.windows import packaged_windows, setup_taskbar_identity


def main() -> int:
    args = sys.argv[1:]
    if args == ["--version"]:
        print(f"Photo Jerny {__version__}")
        return 0
    setup_taskbar_identity()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Photo Jerny")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Photo Jerny")
    apply_theme(app)
    try:
        window = Editor()
    except OSError as exc:
        QMessageBox.critical(None, "Photo Jerny could not start", f"Cannot create the Photo Jerny folder in Documents:\n{exc}")
        return 1
    window.show()
    if len(args) == 1:
        arg = args[0]
        if arg == "--demo":
            window.open_demo()
        elif arg.lower().endswith(".pjerny"):
            window.open_path(Path(arg))
        else:
            window.place([arg])
    if packaged_windows():
        QTimer.singleShot(0, window.prompt_project_registration)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
