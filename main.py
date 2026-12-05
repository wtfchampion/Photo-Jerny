from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication, QMessageBox

from photo_jerny.theme import apply_theme
from photo_jerny.window import Editor


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Photo Jerny")
    app.setOrganizationName("Photo Jerny")
    apply_theme(app)
    try:
        window = Editor()
    except OSError as exc:
        QMessageBox.critical(None, "Photo Jerny could not start", f"Cannot create the Photo Jerny folder in Documents:\n{exc}")
        return 1
    window.show()
    if len(sys.argv) == 2:
        arg = sys.argv[1]
        if arg == "--demo":
            window.open_demo()
        elif arg.lower().endswith(".pjerny"):
            window.open_path(Path(arg))
        else:
            window.place([arg])
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
