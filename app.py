"""Entry point for the File Converter desktop application."""

from __future__ import annotations

import ctypes
import sys


def main() -> int:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FileConverter.Desktop.1")
        except Exception:
            pass

    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication

    from converter.ui import MainWindow, resource_path

    app = QApplication(sys.argv)
    app.setApplicationName("File Converter")
    app.setOrganizationName("FileConverter")
    app.setApplicationDisplayName("File Converter")
    app.setStyle("Fusion")

    font = QFont("Segoe UI", 10)
    app.setFont(font)

    icon_file = resource_path("assets/icon.ico")
    if icon_file.exists():
        app.setWindowIcon(QIcon(str(icon_file)))

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
