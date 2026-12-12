"""Smoke test the local Three.js page inside the app's Qt WebEngine runtime."""

import json
import os
import sys
import time

os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "--no-sandbox --enable-webgl --enable-unsafe-swiftshader",
)

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication
from Frontend.Vision import VisionScreen


app = QApplication([])
screen = VisionScreen()
screen._start_camera = lambda: None
screen.setWindowTitle("Vision 3D render check")
screen.resize(1080, 700)
view = screen.model_view
if view is None:
    raise RuntimeError("Qt WebEngine is unavailable")

result_code = [1]


def finish(code):
    result_code[0] = code
    screen.close()
    app.quit()


def check_jet(result):
    print("[Vision3D Qt jet]", json.dumps(result), flush=True)
    if not result or result.get("model") != "jet" or result.get("blueprintPixels", 0) <= 0:
        finish(1)
        return
    finish(0)


def on_desktop(result):
    print("[Vision3D Qt desktop]", json.dumps(result), flush=True)
    if not result or result.get("blueprintPixels", 0) <= 0:
        view.page().runJavaScript(
            "JSON.stringify({ready:typeof window.getVisionDiagnostics, fault:document.getElementById('fault').textContent})",
            lambda details: (print("[Vision3D Qt page]", details, flush=True), finish(1)),
        )
        return
    screen._last_gesture = "FIST"
    screen._gesture_since = time.monotonic() - 1
    screen._on_frame(1, "FIST", .82, .32, .025)
    QTimer.singleShot(100, lambda: view.page().runJavaScript(
        "window.getVisionDiagnostics()", check_jet
    ))


def on_loaded(success):
    if not success:
        print("[Vision3D Qt] Local page load failed", flush=True)
        finish(1)
        return
    QTimer.singleShot(1200, lambda: view.page().runJavaScript(
        "window.getVisionDiagnostics && window.getVisionDiagnostics()", on_desktop
    ))


view.loadFinished.connect(on_loaded)
QTimer.singleShot(30000, lambda: finish(1))
screen.show()
sys.exit(app.exec_() or result_code[0])
