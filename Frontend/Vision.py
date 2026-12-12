"""Hand-controlled 3D blueprint models for the Vision screen."""

import json
import math
import os
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

try:
    import mediapipe as mp
    MP_IMPORT_ERROR = ""
except Exception as error:
    mp = None
    MP_IMPORT_ERROR = str(error)

import cv2
from PyQt5.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt5.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
    QWebEngineView = None
    WEB_ENGINE_IMPORT_ERROR = "Embedded 3D view is disabled on Qt's offscreen platform."
else:
    try:
        from PyQt5.QtWebEngineWidgets import QWebEngineView
        WEB_ENGINE_IMPORT_ERROR = ""
    except Exception as error:
        QWebEngineView = None
        WEB_ENGINE_IMPORT_ERROR = str(error)


class _VisionAssetHandler(SimpleHTTPRequestHandler):
    def guess_type(self, path):
        if path.endswith((".js", ".mjs")):
            return "application/javascript"
        return super().guess_type(path)

    def log_message(self, format_string, *args):
        pass


def start_vision_asset_server():
    asset_directory = os.path.join(os.path.dirname(__file__), "Files")
    handler = partial(_VisionAssetHandler, directory=asset_directory)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="vision-assets", daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}/Vision3D.html"


class CameraWorker(QThread):
    frame_ready = pyqtSignal(int, str, float, float, float)
    camera_error = pyqtSignal(str)

    def __init__(self, camera_index=0, parent=None):
        super().__init__(parent)
        self.camera_index = camera_index
        self._running = True
        self.tracking_available = mp is not None
        self.tracking_error = MP_IMPORT_ERROR

    def stop(self):
        self._running = False
        self.wait(1500)

    def run(self):
        camera = None
        hands = None
        try:
            if mp is None:
                raise RuntimeError(f"MediaPipe could not be imported: {MP_IMPORT_ERROR}")
            hands = mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=2,
                min_detection_confidence=0.55,
                min_tracking_confidence=0.5,
            )
        except Exception as error:
            self.tracking_available = False
            self.tracking_error = str(error)
            self.camera_error.emit(f"Hand tracker could not initialize: {error}")
            return

        try:
            camera = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
            if not camera.isOpened():
                camera.release()
                camera = cv2.VideoCapture(self.camera_index)
        except Exception as error:
            self.camera_error.emit(f"Could not start the camera: {error}")
            hands.close()
            return

        if not camera.isOpened():
            camera.release()
            hands.close()
            self.camera_error.emit("Camera unavailable. Check permissions or connect a camera.")
            return

        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        try:
            while self._running:
                ok, frame = camera.read()
                if not ok:
                    self.msleep(40)
                    continue

                frame = cv2.flip(frame, 1)
                gesture, count = "NO HAND", 0
                hand_x = hand_y = 0.5
                pinch = 0.12
                if hands is not None:
                    try:
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        result = hands.process(rgb)
                    except Exception as error:
                        self.tracking_available = False
                        self.tracking_error = str(error)
                        try:
                            hands.close()
                        except Exception:
                            pass
                        hands = None
                        result = None

                    if result and result.multi_hand_landmarks:
                        count = len(result.multi_hand_landmarks)
                        landmarks = result.multi_hand_landmarks[0].landmark
                        palm = landmarks[9]
                        hand_x = float(palm.x)
                        hand_y = float(palm.y)
                        thumb = landmarks[4]
                        index = landmarks[8]
                        pinch = math.hypot(thumb.x - index.x, thumb.y - index.y)
                        fingers = [
                            landmarks[tip].y < landmarks[tip - 2].y
                            for tip in (8, 12, 16, 20)
                        ]
                        if pinch < 0.065:
                            gesture = "PINCH"
                        elif sum(fingers) >= 3:
                            gesture = "OPEN PALM"
                        elif sum(fingers) == 0:
                            gesture = "FIST"
                        else:
                            gesture = "TRACKING"

                self.frame_ready.emit(count, gesture, hand_x, hand_y, pinch)
                self.msleep(25)
        except Exception as error:
            self.tracking_available = False
            self.tracking_error = str(error)
            self.camera_error.emit(f"Hand tracking stopped: {error}")
        finally:
            if hands is not None:
                try:
                    hands.close()
                except Exception:
                    pass
            if camera is not None:
                camera.release()


class VisionScreen(QWidget):
    MODELS = {"ROBOT": "robot", "JET PLANE": "jet"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("VisionScreen")
        self.setStyleSheet("""
            QWidget#VisionScreen { background: #10191f; color: #edf4f0; }
            QLabel { background: transparent; }
            QPushButton { border-radius: 6px; }
        """)
        self.worker = None
        self._resume_face_emotion = False
        self._web_ready = False
        self._last_web_update = 0.0
        self._last_gesture = "NO HAND"
        self._gesture_since = time.monotonic()
        self._last_model_gesture = ""
        self._model = "robot"
        self._hand_count = 0
        self._asset_server = None
        self._page_started = False

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        title_block = QVBoxLayout()
        title_block.setSpacing(3)
        title = QLabel("VISION / BLUEPRINT LAB")
        title.setStyleSheet("color:#eaf3ef; font:700 18px 'Segoe UI';")
        subtitle = QLabel("HAND CONTROL  /  3D OBJECT STUDY")
        subtitle.setStyleSheet("color:#94aaa9; font:10px 'Segoe UI';")
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        header.addLayout(title_block)
        header.addStretch()
        self.status = QLabel("CAMERA OFF")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setStyleSheet(self._status_style("off"))
        header.addWidget(self.status)
        root.addLayout(header)

        workspace = QHBoxLayout()
        workspace.setSpacing(14)
        if QWebEngineView is not None:
            self.model_view = QWebEngineView(self)
            self.model_view.setMinimumSize(400, 320)
            self.model_view.setStyleSheet(
                "background:#071721; border:1px solid #31545a; border-radius:8px;"
            )
            self.model_view.loadFinished.connect(self._on_3d_loaded)
            workspace.addWidget(self.model_view, 1)
        else:
            self.model_view = None
            fallback = QLabel(
                "3D view unavailable\n\nInstall PyQtWebEngine, then restart Max.\n"
                f"{WEB_ENGINE_IMPORT_ERROR[:180]}"
            )
            fallback.setAlignment(Qt.AlignCenter)
            fallback.setMinimumSize(400, 320)
            fallback.setStyleSheet(
                "background:#071721; color:#ffbf69; border:1px solid #31545a; "
                "border-radius:8px; font:12px 'Segoe UI';"
            )
            workspace.addWidget(fallback, 1)

        telemetry = QVBoxLayout()
        telemetry.setContentsMargins(8, 6, 4, 4)
        telemetry.setSpacing(8)
        telemetry_title = QLabel("TELEMETRY")
        telemetry_title.setStyleSheet("color:#65e5e0; font:700 10px 'Segoe UI';")
        telemetry.addWidget(telemetry_title)
        self.model_label = QLabel("ROBOT / R-01")
        self.model_label.setStyleSheet("color:#edf4f0; font:700 15px 'Segoe UI';")
        telemetry.addWidget(self.model_label)
        self.hands_label = self._metric_label("HANDS DETECTED", "0")
        telemetry.addWidget(self.hands_label)
        self.gesture_label = self._metric_label("POSE", "NO HAND")
        telemetry.addWidget(self.gesture_label)
        self.position_label = self._metric_label("HAND POSITION", "X 0.50  /  Y 0.50")
        telemetry.addWidget(self.position_label)
        telemetry.addStretch()
        workspace.addLayout(telemetry)
        root.addLayout(workspace, 1)

        footer = QHBoxLayout()
        self.help_label = QLabel(
            "Move hand: rotate  |  Pinch: zoom  |  Open palm: robot  |  Fist: jet"
        )
        self.help_label.setWordWrap(True)
        self.help_label.setStyleSheet("color:#a5b9b6; font:10px 'Segoe UI';")
        footer.addWidget(self.help_label, 1)

        self.model_group = QButtonGroup(self)
        self.model_group.setExclusive(True)
        self.model_buttons = {}
        for label in self.MODELS:
            button = QPushButton(label)
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(
                "QPushButton{background:#202e34;color:#c3d2ce;border:1px solid #3b5960;"
                "padding:9px 13px;font:700 9px 'Segoe UI';}"
                "QPushButton:hover{background:#2b4147;}"
                "QPushButton:checked{background:#236b68;color:#f2ffff;border-color:#65e5e0;}"
            )
            model = self.MODELS[label]
            button.clicked.connect(lambda checked=False, value=model: self._set_model(value))
            self.model_group.addButton(button)
            self.model_buttons[model] = button
            footer.addWidget(button)
        self.model_buttons[self._model].setChecked(True)

        self.toggle_button = QPushButton("START CAMERA")
        self.toggle_button.setCursor(Qt.PointingHandCursor)
        self.toggle_button.setStyleSheet(
            "QPushButton{background:#bd614c;color:#fff8f3;border:1px solid #e38b6f;"
            "padding:9px 15px;font:700 9px 'Segoe UI';}"
            "QPushButton:hover{background:#d27158;}"
        )
        self.toggle_button.clicked.connect(self.toggle_camera)
        footer.addWidget(self.toggle_button)
        root.addLayout(footer)

    @staticmethod
    def _metric_label(caption, value):
        label = QLabel(f"{caption}\n{value}")
        label.setStyleSheet(
            "color:#a8bbb8; font:10px 'Segoe UI'; padding:9px 0; "
            "border-bottom:1px solid #2d4148;"
        )
        return label

    @staticmethod
    def _status_style(state):
        palette = {
            "off": ("#f0b46f", "#392a1d", "#765333"),
            "starting": ("#f0b46f", "#392a1d", "#765333"),
            "online": ("#79dfb6", "#1b3b31", "#39775e"),
            "error": ("#ff927d", "#442923", "#875044"),
        }
        foreground, background, border = palette.get(state, palette["off"])
        return (
            f"color:{foreground}; background:{background}; border:1px solid {border};"
            "border-radius:6px; padding:7px 11px; font:700 9px 'Segoe UI';"
        )

    def _set_status(self, text, state):
        self.status.setText(text)
        self.status.setStyleSheet(self._status_style(state))

    def _on_3d_loaded(self, success):
        self._web_ready = bool(success)
        if not success:
            self._set_status("3D VIEW UNAVAILABLE", "error")
            self.help_label.setText("Could not load the local 3D blueprint scene.")
            return
        self._set_model(self._model)
        self._send_hand_state(0, "NO HAND", .5, .5, .12)

    def _load_3d_scene(self):
        if self.model_view is None or self._page_started:
            return
        self._page_started = True
        try:
            self._asset_server, vision_url = start_vision_asset_server()
            self.model_view.load(QUrl(vision_url))
        except Exception as error:
            self._set_status("3D VIEW UNAVAILABLE", "error")
            self.help_label.setText(f"Could not start the local 3D scene: {error}")

    def _set_model(self, model):
        if model not in {"robot", "jet"}:
            return
        self._model = model
        self.model_label.setText("ROBOT / R-01" if model == "robot" else "JET / F-04")
        self.model_buttons[model].setChecked(True)
        if self._web_ready and self.model_view is not None:
            self.model_view.page().runJavaScript(f"window.selectModel({json.dumps(model)})")

    def _send_hand_state(self, count, gesture, hand_x, hand_y, pinch):
        if not self._web_ready or self.model_view is None:
            return
        script = (
            "window.setHandState("
            f"{hand_x:.4f},{hand_y:.4f},{pinch:.4f},"
            f"{json.dumps(gesture)},{int(count)})"
        )
        self.model_view.page().runJavaScript(script)

    def toggle_camera(self):
        if self.worker is not None:
            self.worker.stop()
            self.worker = None
            self.toggle_button.setText("START CAMERA")
            self._set_status("CAMERA OFF", "off")
            self.hands_label.setText("HANDS DETECTED\n0")
            self.gesture_label.setText("POSE\nNO HAND")
            return
        self._start_camera()

    def _start_camera(self):
        if self.worker is not None:
            return
        self._pause_face_emotion()
        self.worker = CameraWorker(parent=self)
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.camera_error.connect(self._camera_error)
        self.worker.finished.connect(self._worker_finished)
        self.worker.start()
        self.toggle_button.setText("STOP CAMERA")
        self._set_status("STARTING CAMERA", "starting")

    def showEvent(self, event):
        super().showEvent(event)
        self._load_3d_scene()
        if self.worker is None:
            self._start_camera()

    def _face_emotion_enabled(self):
        settings_path = os.path.join(os.path.dirname(__file__), "Files", "Settings.json")
        try:
            with open(settings_path, "r", encoding="utf-8") as settings_file:
                settings = json.load(settings_file)
            return bool(settings.get("FaceEmotion", True))
        except Exception:
            return True

    def _pause_face_emotion(self):
        if self._resume_face_emotion or not self._face_emotion_enabled():
            return
        try:
            from Backend.FaceEmotion import is_detector_running, stop_face_emotion_detector
            self._resume_face_emotion = is_detector_running()
            if self._resume_face_emotion:
                stop_face_emotion_detector()
        except Exception as error:
            print(f"[Vision] Could not pause face emotion camera: {error}")

    def _restore_face_emotion(self):
        if not self._resume_face_emotion:
            return
        self._resume_face_emotion = False
        if not self._face_emotion_enabled():
            return
        try:
            from Backend.FaceEmotion import start_face_emotion_detector
            start_face_emotion_detector()
        except Exception as error:
            print(f"[Vision] Could not resume face emotion camera: {error}")

    def _on_frame(self, count, gesture, hand_x, hand_y, pinch):
        self._hand_count = count
        self.hands_label.setText(f"HANDS DETECTED\n{count}")
        self.gesture_label.setText(f"POSE\n{gesture}")
        self.position_label.setText(f"HAND POSITION\nX {hand_x:.2f}  /  Y {hand_y:.2f}")

        tracker_ready = self.worker is not None and self.worker.tracking_available
        if tracker_ready:
            self._set_status("HAND TRACKING ONLINE", "online")
        else:
            self._set_status("CAMERA ON / TRACKING OFF", "error")
            reason = self.worker.tracking_error if self.worker else MP_IMPORT_ERROR
            if reason:
                self.help_label.setText(f"Hand tracker could not start: {reason[:140]}")

        now = time.monotonic()
        if now - self._last_web_update >= .04:
            self._send_hand_state(count, gesture, hand_x, hand_y, pinch)
            self._last_web_update = now

        if gesture != self._last_gesture:
            self._last_gesture = gesture
            self._gesture_since = now
        if now - self._gesture_since >= .65 and gesture != self._last_model_gesture:
            gesture_models = {"OPEN PALM": "robot", "FIST": "jet"}
            model = gesture_models.get(gesture)
            if model:
                self._set_model(model)
                self._last_model_gesture = gesture

    def _camera_error(self, message):
        self._set_status("VISION START FAILED", "error")
        self.hands_label.setText("HANDS DETECTED\n0")
        self.gesture_label.setText("POSE\nNO HAND")
        self.help_label.setText(message)
        self.toggle_button.setText("START CAMERA")

    def _worker_finished(self):
        if self.worker is not None and not self.worker.isRunning():
            self.worker = None
            self.toggle_button.setText("START CAMERA")

    def closeEvent(self, event):
        if self.worker is not None:
            self.worker.stop()
            self.worker = None
        self._restore_face_emotion()
        if self._asset_server is not None:
            self._asset_server.shutdown()
            self._asset_server.server_close()
            self._asset_server = None
        super().closeEvent(event)

    def hideEvent(self, event):
        if self.worker is not None:
            self.worker.stop()
            self.worker = None
            self.toggle_button.setText("START CAMERA")
            self._set_status("CAMERA OFF", "off")
        self._restore_face_emotion()
        super().hideEvent(event)
