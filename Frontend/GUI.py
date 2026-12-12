import sys
import os
import cv2
import threading
import json

# MediaPipe must load before Qt on Windows because Qt's bundled DLLs can
# prevent MediaPipe's native framework bindings from initializing.
try:
    import mediapipe
except Exception:
    pass

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QTextEdit, QVBoxLayout,
    QHBoxLayout, QWidget, QFrame, QLabel,
    QPushButton, QStackedWidget, QLineEdit, QScrollArea,
    QDialog, QPlainTextEdit, QMessageBox, QCheckBox
)
from PyQt5.QtGui import (
    QIcon, QColor, QTextCharFormat, QFont,
    QPixmap, QTextBlockFormat, QPainter, QImage
)
from PyQt5.QtCore import Qt, QSize, QTimer, QEvent, pyqtSignal, QObject
try:
    from .Vision import VisionScreen
except ImportError:
    from Vision import VisionScreen


# ----------------------------
# Base Paths
# ----------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
DATA_DIR = os.path.join(BASE_DIR, "..", "Data")
FILES_DIR = os.path.join(BASE_DIR, "Files")
GRAPHICS_DIR = os.path.join(BASE_DIR, "Graphics")

DATA_DIR = os.path.abspath(DATA_DIR)
FILES_DIR = os.path.abspath(FILES_DIR)
GRAPHICS_DIR = os.path.abspath(GRAPHICS_DIR)

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

CURRENT_MODE = "voice"
_mini_assistant_callback = None

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(FILES_DIR, exist_ok=True)


# ----------------------------
# Utility Functions
# ----------------------------
def ensure_file(filepath, default_text=""):
    if not os.path.exists(filepath):
        with open(filepath, "w", encoding="utf-8") as file:
            file.write(default_text)


def GraphicsPath(filename):
    path = os.path.join(GRAPHICS_DIR, filename)
    if not os.path.exists(path):
        print(f"Missing graphics file: {path}")
    return path


def DataPath(filename):
    return os.path.join(DATA_DIR, filename)


def FilesPath(filename):
    return os.path.join(FILES_DIR, filename)


def QueryFinalCorrection(new_query):
    query_words = new_query.split()
    if not query_words:
        return ""
    question_words = [
        "how", "what", "who", "where", "when", "why",
        "which", "whose", "whom", "can you", "what's",
        "where's", "how's"
    ]
    if any(word + " " in new_query.lower() for word in question_words):
        if query_words[-1][-1] in [".", "?", "!"]:
            new_query = new_query[:-1] + "?"
        else:
            new_query += "?"
    else:
        if query_words[-1][-1] in [".", "?", "!"]:
            new_query = new_query[:-1] + "."
        else:
            new_query += "."
    return new_query.capitalize()


def SetMicrophoneStatus(command):
    with open(FilesPath("Mic.data"), "w", encoding="utf-8") as file:
        file.write(command)


def GetMicrophoneStatus():
    ensure_file(FilesPath("Mic.data"), "False")
    with open(FilesPath("Mic.data"), "r", encoding="utf-8") as file:
        return file.read().strip()


def SetAssistantStatus(status):
    with open(FilesPath("Status.data"), "w", encoding="utf-8") as file:
        file.write(status)


def GetAssistantStatus():
    ensure_file(FilesPath("Status.data"), "Available...")
    with open(FilesPath("Status.data"), "r", encoding="utf-8") as file:
        return file.read().strip()


def ShowTextToScreen(text):
    with open(FilesPath("Responses.data"), "w", encoding="utf-8") as file:
        file.write(text)


def SetMode(mode):
    global CURRENT_MODE
    CURRENT_MODE = mode
    with open(FilesPath("Mode.data"), "w", encoding="utf-8") as file:
        file.write(mode)


def GetMode():
    ensure_file(FilesPath("Mode.data"), "voice")
    with open(FilesPath("Mode.data"), "r", encoding="utf-8") as file:
        return file.read().strip()


def SetChatInput(text):
    with open(FilesPath("ChatInput.data"), "w", encoding="utf-8") as file:
        file.write(text)


def GetChatInput():
    ensure_file(FilesPath("ChatInput.data"), "")
    with open(FilesPath("ChatInput.data"), "r", encoding="utf-8") as file:
        return file.read().strip()


def SetMiniAssistantCallback(callback):
    global _mini_assistant_callback
    _mini_assistant_callback = callback


ensure_file(FilesPath("Mic.data"), "False")
ensure_file(FilesPath("Status.data"), "Available...")
ensure_file(FilesPath("Responses.data"), "")
ensure_file(FilesPath("Mode.data"), "voice")
ensure_file(FilesPath("ChatInput.data"), "")


# ----------------------------
# Shared Video Player
# ----------------------------
class SharedVideoPlayer(QObject):
    frame_ready = pyqtSignal(QImage)

    def __init__(self, video_path, fps=30):
        super().__init__()
        self._path    = video_path
        self._fps     = fps
        self._running = False
        self._thread  = None

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread  = threading.Thread(target=self._decode_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def _decode_loop(self):
        cap = cv2.VideoCapture(self._path)
        if not cap.isOpened():
            print(f"[Video] Failed to open: {self._path}")
            return
        interval = 1.0 / self._fps
        import time

        # QApplication ready hone ka wait
        from PyQt5.QtWidgets import QApplication
        while QApplication.instance() is None:
            time.sleep(0.1)
        time.sleep(0.5)

        while self._running:
            
            t0 = time.perf_counter()
            ret, frame = cap.read()
            if not ret:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame = cap.read()
            if ret:
                try:
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    h, w, ch  = frame_rgb.shape
                    bpl       = ch * w
                    img_data  = frame_rgb.copy()
                    qimg = QImage(img_data.data, w, h, bpl, QImage.Format_RGB888).copy()
                    self.frame_ready.emit(qimg)
                except RuntimeError:
                    # Qt object deleted — stop gracefully
                    break
            elapsed = time.perf_counter() - t0
            sleep_t = interval - elapsed
            if sleep_t > 0:
                time.sleep(sleep_t)
        cap.release()


# Strong global reference — prevent garbage collection
_shared_video = None
_video_ref = None

def get_shared_video(video_path):
    global _shared_video, _video_ref
    if _shared_video is None:
        if not os.path.exists(video_path):
            print(f"[Video] File nahi mili: {video_path}")
            return None
        _shared_video = SharedVideoPlayer(video_path, fps=30)
        _video_ref = _shared_video  # Strong reference — prevent GC
        _shared_video.start()
    return _shared_video


# ----------------------------
# File Poller
# ----------------------------
class FilePoller(QObject):
    response_changed = pyqtSignal(str)
    status_changed   = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._running     = False
        self._thread      = None
        self._last_resp   = ""
        self._last_status = ""

    def start(self):
        self._running = True
        self._thread  = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False

    def _poll_loop(self):
        import time
        while self._running:
            try:
                resp_path   = FilesPath("Responses.data")
                status_path = FilesPath("Status.data")
                if os.path.exists(resp_path):
                    with open(resp_path, "r", encoding="utf-8") as f:
                        resp = f.read().strip()
                    if resp and resp != self._last_resp:
                        self._last_resp = resp
                        self.response_changed.emit(resp)
                if os.path.exists(status_path):
                    with open(status_path, "r", encoding="utf-8") as f:
                        status = f.read().strip()
                    if status != self._last_status:
                        self._last_status = status
                        self.status_changed.emit(status)
            except Exception as e:
                print(f"[FilePoller] {e}")
            time.sleep(0.3)


# Strong global reference
_file_poller = None
_poller_ref = None

def get_file_poller():
    global _file_poller, _poller_ref
    if _file_poller is None:
        _file_poller = FilePoller()
        _poller_ref = _file_poller  # Strong reference
        _file_poller.start()
    return _file_poller


# ----------------------------
# Futuristic Chat Bubble
# ----------------------------
class ChatBubble(QWidget):
    def __init__(self, text, is_user=False, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 8, 3)

        icon = QLabel("YOU" if is_user else "MAX")
        icon.setFixedSize(36, 36)
        icon.setAlignment(Qt.AlignCenter)
        icon.setFont(QFont("Segoe UI", 8, QFont.DemiBold))

        if is_user:
            icon.setStyleSheet("""
                background: rgba(99,102,241,0.14);
                border: 1px solid rgba(129,140,248,0.35);
                border-radius: 4px;
                color: #c7d2fe;
            """)
        else:
            icon.setStyleSheet("""
                background: rgba(45,212,191,0.1);
                border: 1px solid rgba(45,212,191,0.32);
                border-radius: 4px;
                color: #99f6e4;
            """)

        msg = QLabel(text)
        msg.setTextFormat(Qt.PlainText)
        msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        msg.setWordWrap(True)
        msg.setFont(QFont("Segoe UI", 10))
        msg.setMaximumWidth(600)

        if is_user:
            msg.setStyleSheet("""
                background: #17182a;
                border: 1px solid #30314a;
                border-radius: 8px;
                padding: 10px 14px;
                color: #e6e7ff;
            """)
            layout.addStretch()
            layout.addWidget(msg)
            layout.addSpacing(6)
            layout.addWidget(icon)
        else:
            msg.setStyleSheet("""
                background: #111923;
                border: 1px solid #273443;
                border-radius: 8px;
                padding: 10px 14px;
                color: #e2eaf2;
            """)
            layout.addWidget(icon)
            layout.addSpacing(6)
            layout.addWidget(msg)
            layout.addStretch()


# ----------------------------
# Futuristic Chat Screen
# ----------------------------
class FuturisticChatScreen(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:#0b0f14; color:#e5e7eb;")
        self._last_response = ""

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Header with gradient
        header = QWidget()
        header.setFixedHeight(56)
        header.setStyleSheet("background:#111820; border-bottom:1px solid #26313d;")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 0, 20, 0)

        title = QLabel("JARVIS  /  PERSONAL ASSISTANT")
        title.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
        title.setStyleSheet("color:#e5edf5; background:transparent;")
        self.status_lbl = QLabel("● ONLINE")
        self.status_lbl.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        self.status_lbl.setStyleSheet("""
            color: #72d6a1;
            background: transparent;
        """)
        
        # Emotion display label with better styling
        self.emotion_lbl = QLabel("😐 NEUTRAL")
        self.emotion_lbl.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
        self.emotion_lbl.setStyleSheet("""
            color: #b6c5d8;
            background: #171f2a;
            border: 1px solid #2b3948;
            border-radius: 4px;
            padding: 2px 6px;
        """)
        self.emotion_lbl.setMinimumWidth(140)

        header_layout.addWidget(title)
        header_layout.addStretch()
        header_layout.addWidget(self.emotion_lbl)
        header_layout.addWidget(self.status_lbl)
        main_layout.addWidget(header)

        # Messages
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("""
            QScrollArea { 
                border: none; 
                background: transparent;
            }
            QScrollBar:vertical { 
                background: rgba(0,100,200,0.1); 
                width: 8px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical { 
                background: rgba(0,255,255,0.4); 
                border-radius: 4px;
                min-height: 20px;
            }
            QScrollBar::handle:vertical:hover { 
                background: rgba(0,255,255,0.7);
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { 
                height: 0px; 
            }
        """)

        self.msgs_widget = QWidget()
        self.msgs_widget.setStyleSheet("background: transparent;")
        self.msgs_layout = QVBoxLayout(self.msgs_widget)
        self.msgs_layout.setContentsMargins(16, 16, 16, 16)
        self.msgs_layout.setSpacing(10)
        self.msgs_layout.addStretch()

        self.scroll.setWidget(self.msgs_widget)
        main_layout.addWidget(self.scroll, 1)

        # Input
        input_area = QWidget()
        input_area.setFixedHeight(68)
        input_area.setStyleSheet("background:#111820; border-top:1px solid #26313d;")
        input_layout = QHBoxLayout(input_area)
        input_layout.setContentsMargins(16, 14, 16, 14)
        input_layout.setSpacing(10)

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Ask Jarvis or enter a command")
        self.input_box.setFont(QFont("Segoe UI", 10))
        self.input_box.setStyleSheet("""
            QLineEdit {
                background: #151d27;
                border: 1px solid #354556;
                border-radius: 8px;
                padding: 8px 14px;
                color: #edf3f8;
                selection-background-color: rgba(0,255,255,0.5);
            }
            QLineEdit:focus {
                border: 1px solid #6f9cc0;
                background: #182330;
            }
            QLineEdit::placeholder {
                color: #718198;
            }
        """)
        self.input_box.returnPressed.connect(self.send_message)

        send_btn = QPushButton("Send")
        send_btn.setFixedSize(100, 42)
        send_btn.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        send_btn.setStyleSheet("""
            QPushButton { background:#1f3445; border:1px solid #3e6277; border-radius:7px; color:#e5f3fb; }
            QPushButton:hover { background:#29475d; border-color:#5c8aa5; }
            QPushButton:pressed { background:#182a38; }
        """)
        send_btn.clicked.connect(self.send_message)

        input_layout.addWidget(self.input_box)
        input_layout.addWidget(send_btn)
        main_layout.addWidget(input_area)

        # Connect poller
        try:
            poller = get_file_poller()
            poller.status_changed.connect(self._on_status)
            poller.response_changed.connect(self._on_response)
        except Exception as e:
            print(f"[FCS] Poller error: {e}")

        # Blink timer
        self._blink = True
        self._blink_timer = QTimer(self)
        self._blink_timer.timeout.connect(self._blink_status)
        self._blink_timer.start(800)
        
        # Emotion display timer
        self._emotion_timer = QTimer(self)
        self._emotion_timer.timeout.connect(self._update_emotion)
        self._emotion_timer.start(1000)  # Update every second

        self._add_bubble("Hi, I'm ready to help. What would you like to do?", is_user=False)
    
    def _get_setting(self, key, default=""):
        """Get a setting from Settings.json"""
        try:
            settings_file = FilesPath("Settings.json")
            if os.path.exists(settings_file):
                with open(settings_file, "r", encoding="utf-8") as f:
                    settings = json.load(f)
                    return settings.get(key, default)
        except Exception:
            pass
        return default
    
    def _update_emotion(self):
        """Update the emotion label with current face emotion"""
        try:
            # Only update if face emotion is enabled
            face_emotion_enabled = self._get_setting("FaceEmotion", True)
            if not face_emotion_enabled:
                if hasattr(self, 'emotion_lbl'):
                    self.emotion_lbl.setText("😐 NEUTRAL")
                return
            
            try:
                from Backend.FaceEmotion import get_emotion_string
            except (ImportError, ModuleNotFoundError):
                try:
                    from FaceEmotion import get_emotion_string
                except (ImportError, ModuleNotFoundError):
                    return  # Module not available yet
            
            emotion_str = get_emotion_string()
            if hasattr(self, 'emotion_lbl') and emotion_str:
                self.emotion_lbl.setText(emotion_str)
        except Exception:
            # Silently handle errors, update to default
            if hasattr(self, 'emotion_lbl'):
                self.emotion_lbl.setText("😐 NEUTRAL")


    def _blink_status(self):
        self._blink = not self._blink
        dot = "●" if self._blink else "○"
        try:
            status = GetAssistantStatus()
            self.status_lbl.setText(f"{dot} {status.upper()}")
        except:
            pass

    def _add_bubble(self, text, is_user=False):
        bubble = ChatBubble(text, is_user=is_user)
        self.msgs_layout.insertWidget(self.msgs_layout.count() - 1, bubble)
        QTimer.singleShot(80, self._scroll_bottom)

    def _scroll_bottom(self):
        self.scroll.verticalScrollBar().setValue(
            self.scroll.verticalScrollBar().maximum()
        )

    def send_message(self):
        text = self.input_box.text().strip()
        if not text:
            return
        self._add_bubble(text, is_user=True)
        self.input_box.clear()
        SetChatInput(text)

    def _on_status(self, status):
        self.status_lbl.setText(f"● {status.upper()}")

    def _on_response(self, response):
        if response == self._last_response:
            return
        self._last_response = response
        assistant_names = ["max", "ai", "nexus", "nova", "jarvis", "assistant"]
        response = response.strip()
        if not response:
            return

        first_line, _, rest = response.partition("\n")
        if ": " in first_line:
            role, content = first_line.split(": ", 1)
            role = role.strip().lower()
            if any(name in role for name in assistant_names) or role in ["you", "user"]:
                full_content = content.strip()
                if rest.strip():
                    full_content = f"{full_content}\n{rest.strip()}".strip()
                if full_content:
                    self._add_bubble(full_content, is_user=role in ["you", "user"])
                return

        self._add_bubble(response, is_user=False)


# ----------------------------
# Chat Section (Voice Mode)
# ----------------------------
class ChatSection(QWidget):
    def __init__(self):
        super(ChatSection, self).__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 40, 20, 20)
        layout.setSpacing(15)
        self.setStyleSheet("background-color: black;")

        self.chat_text_edit = QTextEdit()
        self.chat_text_edit.setReadOnly(True)
        self.chat_text_edit.setTextInteractionFlags(Qt.NoTextInteraction)
        self.chat_text_edit.setFrameStyle(QFrame.NoFrame)
        self.chat_text_edit.setStyleSheet("""
            QTextEdit {
                background-color: black; color: white;
                border: none; padding: 10px;
            }
            QScrollBar:vertical { border: none; background: black; width: 10px; margin: 0px; }
            QScrollBar::handle:vertical { background: white; min-height: 20px; border-radius: 4px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { background: black; height: 0px; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
        """)
        layout.addWidget(self.chat_text_edit, 1)

        self.video_label = QLabel()
        self.video_label.setStyleSheet("border: none; background-color: black;")
        self.video_label.setAlignment(Qt.AlignRight | Qt.AlignBottom)
        self.video_label.setFixedSize(480, 270)
        layout.addWidget(self.video_label)

        self.label = QLabel("")
        self.label.setStyleSheet("""
            color: white; font-size: 16px;
            border: none; background-color: black; padding-right: 20px;
        """)
        self.label.setAlignment(Qt.AlignRight)
        layout.addWidget(self.label)

        font = QFont()
        font.setPointSize(13)
        self.chat_text_edit.setFont(font)

        video_path = GraphicsPath("Jarvis.mp4")
        player = get_shared_video(video_path)
        if player:
            player.frame_ready.connect(self._on_video_frame)

        try:
            poller = get_file_poller()
            poller.response_changed.connect(self._on_response)
            poller.status_changed.connect(self._on_status)
        except Exception as e:
            print(f"[ChatSection] Poller error: {e}")

        self.chat_text_edit.viewport().installEventFilter(self)

    def _on_video_frame(self, image: QImage):
        pixmap = QPixmap.fromImage(image)
        scaled = pixmap.scaled(480, 270, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.video_label.setPixmap(scaled)

    def _on_response(self, text: str):
        self.addMessage(message=text, color="white")

    def _on_status(self, text: str):
        self.label.setText(text)

    def eventFilter(self, obj, event):
        if obj is self.chat_text_edit.viewport() and event.type() == QEvent.Wheel:
            return False
        return super(ChatSection, self).eventFilter(obj, event)

    def addMessage(self, message, color):
        cursor = self.chat_text_edit.textCursor()
        text_format  = QTextCharFormat()
        block_format = QTextBlockFormat()
        block_format.setTopMargin(10)
        block_format.setLeftMargin(10)
        text_format.setForeground(QColor(color))
        cursor.setBlockFormat(block_format)
        cursor.setCharFormat(text_format)
        cursor.insertText(message + "\n")
        self.chat_text_edit.setTextCursor(cursor)
        self.chat_text_edit.ensureCursorVisible()


# ----------------------------
# Initial Screen
# ----------------------------
class InitialScreen(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 30)
        layout.setSpacing(20)
        self.setLayout(layout)
        self.setStyleSheet("background-color: black;")

        self.gif_label = QLabel()
        self.gif_label.setAlignment(Qt.AlignCenter)
        self.gif_label.setStyleSheet("background-color: black; border: none; color: white;")

        screen = QApplication.primaryScreen().availableGeometry()
        self.sw, self.sh = screen.width(), screen.height()
        self.gif_label.setMinimumSize(self.sw, self.sh - 120)

        video_path = GraphicsPath("Jarvis.mp4")
        player = get_shared_video(video_path)
        if player:
            player.frame_ready.connect(self._on_video_frame)

        layout.addWidget(self.gif_label, alignment=Qt.AlignCenter)

    def _on_video_frame(self, image: QImage):
        pixmap = QPixmap.fromImage(image)
        scaled = pixmap.scaled(self.sw, self.sh - 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.gif_label.setPixmap(scaled)


# ----------------------------
# Message Screen
# ----------------------------
class MessageScreen(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: black;")
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(ChatSection())
        self.setLayout(layout)


# ----------------------------
# ----------------------------
# General Settings Dialog
# ----------------------------
class GeneralSettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("General Settings")
        self.setMinimumWidth(440)
        self.setStyleSheet("""
            QDialog { background: #050510; color: #00f5ff; }
            QLabel { color: #00f5ff; background: transparent; }
            QLineEdit, QPlainTextEdit, QCheckBox {
                background: rgba(0,245,255,0.05);
                border: 1px solid rgba(0,245,255,0.35);
                border-radius: 6px;
                color: #dffcff;
                padding: 8px;
            }
            QCheckBox {
                background: transparent;
                border: none;
                padding: 0px;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
            }
            QCheckBox::indicator:unchecked {
                background: rgba(0,245,255,0.1);
                border: 1px solid rgba(0,245,255,0.5);
            }
            QCheckBox::indicator:checked {
                background: rgba(0,100,200,0.8);
                border: 1px solid rgba(0,245,255,0.9);
            }
            QPushButton {
                background: rgba(0,245,255,0.12);
                border: 1px solid rgba(0,245,255,0.55);
                border-radius: 6px;
                color: #00f5ff;
                padding: 8px 14px;
            }
            QPushButton:hover {
                background: rgba(0,245,255,0.22);
                border: 1px solid #00f5ff;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        title = QLabel("GENERAL SETTINGS")
        title.setFont(QFont("Courier New", 13, QFont.Bold))
        layout.addWidget(title)

        # Offline Mode Toggle
        offline_label = QLabel("Offline Mode")
        offline_label.setFont(QFont("Courier New", 10, QFont.Bold))
        layout.addWidget(offline_label)

        offline_info = QLabel("Enable offline mode to answer queries locally without internet.")
        offline_info.setFont(QFont("Courier New", 8))
        offline_info.setStyleSheet("color: rgba(0,245,255,0.7); background: transparent;")
        layout.addWidget(offline_info)

        self.offline_checkbox = QCheckBox("Use offline mode for all queries")
        self.offline_checkbox.setFont(QFont("Courier New", 9))
        layout.addWidget(self.offline_checkbox)

        # Voice Emotion Detection Toggle
        voice_emotion_label = QLabel("Voice Emotion Detection")
        voice_emotion_label.setFont(QFont("Courier New", 10, QFont.Bold))
        layout.addWidget(voice_emotion_label)

        self.voice_emotion_checkbox = QCheckBox("Detect emotions from voice tone")
        self.voice_emotion_checkbox.setFont(QFont("Courier New", 9))
        self.voice_emotion_checkbox.setChecked(True)
        layout.addWidget(self.voice_emotion_checkbox)

        # Face Emotion Detection Toggle
        face_emotion_label = QLabel("Face Emotion Detection")
        face_emotion_label.setFont(QFont("Courier New", 10, QFont.Bold))
        layout.addWidget(face_emotion_label)

        self.face_emotion_checkbox = QCheckBox("Detect emotions from camera feed")
        self.face_emotion_checkbox.setFont(QFont("Courier New", 9))
        self.face_emotion_checkbox.setChecked(True)
        layout.addWidget(self.face_emotion_checkbox)
        
        # Always Listening Toggle
        listening_label = QLabel("Always Listening Mode")
        listening_label.setFont(QFont("Courier New", 10, QFont.Bold))
        layout.addWidget(listening_label)

        listening_info = QLabel("Stay ready to listen for commands without repeating wake word.")
        listening_info.setFont(QFont("Courier New", 8))
        listening_info.setStyleSheet("color: rgba(0,245,255,0.7); background: transparent;")
        layout.addWidget(listening_info)

        self.always_listening_checkbox = QCheckBox("Always listening for commands")
        self.always_listening_checkbox.setFont(QFont("Courier New", 9))
        self.always_listening_checkbox.setChecked(False)
        layout.addWidget(self.always_listening_checkbox)

        layout.addStretch()

        button_row = QHBoxLayout()
        button_row.addStretch()

        cancel_btn = QPushButton("CLOSE")
        cancel_btn.clicked.connect(self.reject)
        button_row.addWidget(cancel_btn)

        save_btn = QPushButton("SAVE")
        save_btn.clicked.connect(self._save)
        button_row.addWidget(save_btn)
        layout.addLayout(button_row)

        self._load()

    def _load(self):
        try:
            offline_mode = self._get_setting("OfflineMode", "false").lower() == "true"
            voice_emotion = self._get_setting("VoiceEmotion", "true").lower() == "true"
            face_emotion = self._get_setting("FaceEmotion", "true").lower() == "true"
            always_listening = self._get_setting("AlwaysListening", "false").lower() == "true"
            
            self.offline_checkbox.setChecked(offline_mode)
            self.voice_emotion_checkbox.setChecked(voice_emotion)
            self.face_emotion_checkbox.setChecked(face_emotion)
            self.always_listening_checkbox.setChecked(always_listening)
        except Exception as e:
            print(f"[Settings] Load error: {e}")

    def _save(self):
        try:
            self._set_setting("OfflineMode", "true" if self.offline_checkbox.isChecked() else "false")
            self._set_setting("VoiceEmotion", "true" if self.voice_emotion_checkbox.isChecked() else "false")
            self._set_setting("FaceEmotion", "true" if self.face_emotion_checkbox.isChecked() else "false")
            self._set_setting("AlwaysListening", "true" if self.always_listening_checkbox.isChecked() else "false")
            QMessageBox.information(self, "Settings", "Settings saved successfully!")
            self.accept()
        except Exception as e:
            QMessageBox.warning(self, "Settings", f"Could not save settings: {e}")

    def _get_setting(self, key, default=""):
        try:
            settings_file = FilesPath("Settings.json")
            if os.path.exists(settings_file):
                with open(settings_file, "r", encoding="utf-8") as f:
                    settings = json.load(f)
                    return settings.get(key, default)
        except Exception:
            pass
        return default

    def _set_setting(self, key, value):
        try:
            settings_file = FilesPath("Settings.json")
            settings = {}
            if os.path.exists(settings_file):
                with open(settings_file, "r", encoding="utf-8") as f:
                    settings = json.load(f)
            
            settings[key] = value
            with open(settings_file, "w", encoding="utf-8") as f:
                json.dump(settings, f, indent=4)
        except Exception as e:
            raise Exception(f"Could not save setting: {e}")


# ----------------------------
# Women Safety Settings
# ----------------------------
class SafetySettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Women Safety Settings")
        self.setMinimumWidth(440)
        self.setStyleSheet("""
            QDialog { background: #050510; color: #00f5ff; }
            QLabel { color: #00f5ff; background: transparent; }
            QLineEdit, QPlainTextEdit {
                background: rgba(0,245,255,0.05);
                border: 1px solid rgba(0,245,255,0.35);
                border-radius: 6px;
                color: #dffcff;
                padding: 8px;
                selection-background-color: rgba(0,245,255,0.35);
            }
            QPushButton {
                background: rgba(0,245,255,0.12);
                border: 1px solid rgba(0,245,255,0.55);
                border-radius: 6px;
                color: #00f5ff;
                padding: 8px 14px;
            }
            QPushButton:hover {
                background: rgba(0,245,255,0.22);
                border: 1px solid #00f5ff;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        title = QLabel("WOMEN SAFETY")
        title.setFont(QFont("Courier New", 13, QFont.Bold))
        layout.addWidget(title)

        contacts_label = QLabel("Emergency numbers")
        contacts_label.setFont(QFont("Courier New", 10, QFont.Bold))
        layout.addWidget(contacts_label)

        self.contacts_edit = QPlainTextEdit()
        self.contacts_edit.setPlaceholderText("One number per line, e.g. +919876543210")
        self.contacts_edit.setFixedHeight(105)
        layout.addWidget(self.contacts_edit)

        country_label = QLabel("Default country code")
        country_label.setFont(QFont("Courier New", 10, QFont.Bold))
        layout.addWidget(country_label)

        self.country_edit = QLineEdit()
        self.country_edit.setPlaceholderText("+91")
        layout.addWidget(self.country_edit)

        route_label = QLabel("Default safe-route destination")
        route_label.setFont(QFont("Courier New", 10, QFont.Bold))
        layout.addWidget(route_label)

        self.route_edit = QLineEdit()
        self.route_edit.setPlaceholderText("nearest police station")
        layout.addWidget(self.route_edit)

        button_row = QHBoxLayout()
        button_row.addStretch()

        cancel_btn = QPushButton("CANCEL")
        cancel_btn.clicked.connect(self.reject)
        button_row.addWidget(cancel_btn)

        save_btn = QPushButton("SAVE")
        save_btn.clicked.connect(self._save)
        button_row.addWidget(save_btn)
        layout.addLayout(button_row)

        self._load()

    def _load(self):
        try:
            from Backend.WomenSafety import load_config
            config = load_config()
            contacts = config.get("emergency_contacts") or []
            self.contacts_edit.setPlainText("\n".join(contact.get("phone", "") for contact in contacts))
            self.country_edit.setText(config.get("default_country_code", "+91"))
            self.route_edit.setText(config.get("default_route_destination", "nearest police station"))
        except Exception as e:
            QMessageBox.warning(self, "Safety Settings", f"Could not load settings: {e}")

    def _save(self):
        try:
            from Backend.WomenSafety import save_contact_settings
            ok, message = save_contact_settings(
                self.contacts_edit.toPlainText(),
                self.route_edit.text(),
                self.country_edit.text(),
            )
            if not ok:
                QMessageBox.warning(self, "Safety Settings", message)
                return
            QMessageBox.information(self, "Safety Settings", message)
            self.accept()
        except Exception as e:
            QMessageBox.warning(self, "Safety Settings", f"Could not save settings: {e}")


# ----------------------------
# Custom Top Bar
# ----------------------------
class CustomTopBar(QWidget):
    def __init__(self, parent, stacked_widget):
        super().__init__(parent)
        self.parent_window  = parent
        self.stacked_widget = stacked_widget
        self.setFixedHeight(50)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignRight)

        self.mode_btn = QPushButton("💬 CHAT MODE")
        self.mode_btn.setFixedSize(140, 35)
        self.mode_btn.setFont(QFont("Courier New", 9))
        self.mode_btn.setStyleSheet("""
            QPushButton {
                background: rgba(0,245,255,0.08);
                color: #00f5ff;
                border: 1px solid rgba(0,245,255,0.4);
                border-radius: 6px;
                letter-spacing: 1px;
            }
            QPushButton:hover {
                background: rgba(0,245,255,0.18);
                border: 1px solid #00f5ff;
            }
        """)
        self.mode_btn.clicked.connect(self.toggle_mode)
        layout.addWidget(self.mode_btn)

        self.vision_btn = QPushButton("◉ VISION")
        self.vision_btn.setFixedSize(105, 35)
        self.vision_btn.setFont(QFont("Courier New", 9, QFont.Bold))
        self.vision_btn.setStyleSheet(
            "QPushButton{background:rgba(255,45,100,0.08);color:#ff668e;"
            "border:1px solid rgba(255,75,125,0.5);border-radius:6px;}"
            "QPushButton:hover{background:rgba(255,45,100,0.2);}"
        )
        self.vision_btn.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(3))
        layout.addWidget(self.vision_btn)

        buttons = [
            ("Home.png",      self._go_home),
            ("Chats.png",     lambda: self.stacked_widget.setCurrentIndex(1)),
            ("Settings.png",  self.open_general_settings),
            ("Minimize2.png", self.minimize_window),
            ("Close.png",     self.close_window)
        ]

        for icon_file, callback in buttons:
            btn = QPushButton()
            icon_path = GraphicsPath(icon_file)
            icon = QIcon(icon_path)
            btn.setIcon(icon)
            btn.setIconSize(QSize(28, 28))
            btn.setFixedSize(40, 40)
            btn.setStyleSheet("""
                QPushButton { background: transparent; border: none; }
                QPushButton:hover { background-color: #222; border-radius: 8px; }
            """)
            btn.clicked.connect(callback)
            layout.addWidget(btn)

    def _go_home(self):
        SetMode("voice")
        self.mode_btn.setText("💬 CHAT MODE")
        self.stacked_widget.setCurrentIndex(0)

    def toggle_mode(self):
        current = GetMode()
        if current == "voice":
            SetMode("chat")
            self.mode_btn.setText("🎤 VOICE MODE")
            self.stacked_widget.setCurrentIndex(2)
        else:
            SetMode("voice")
            self.mode_btn.setText("💬 CHAT MODE")
            self.stacked_widget.setCurrentIndex(0)

    def open_general_settings(self):
        dialog = GeneralSettingsDialog(self)
        dialog.exec_()

    def open_safety_settings(self):
        dialog = SafetySettingsDialog(self)
        dialog.exec_()

    def minimize_window(self):
        if self.parent_window:
            self.parent_window.showMinimized()

    def close_window(self):
        if self.parent_window:
            self.parent_window.close()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#050510"))


class MiniAssistantWidget(QWidget):
    def __init__(self, main_window):
        super().__init__(None)
        self.main_window = main_window
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedSize(58, 58)

        button = QPushButton("🤖", self)
        button.setGeometry(0, 0, 58, 58)
        button.setToolTip("Click to open Jarvis and start listening")
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet("""
            QPushButton {
                background: rgba(5, 16, 32, 0.94);
                border: 2px solid #00f5ff;
                border-radius: 29px;
                color: #00ffff;
                font-size: 28px;
            }
            QPushButton:hover {
                background: rgba(0, 80, 110, 0.98);
                border-color: #88ffff;
            }
        """)
        button.clicked.connect(self._activate)

    def show_at_screen_edge(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        margin = 20
        self.move(area.right() - self.width() - margin, area.bottom() - self.height() - margin)
        self.show()
        self.raise_()

    def _activate(self):
        self.main_window.showNormal()
        self.main_window.raise_()
        self.main_window.activateWindow()
        if _mini_assistant_callback is not None:
            _mini_assistant_callback("mini emoji")


# ----------------------------
# Main Window
# ----------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        try:
            self.setWindowFlags(Qt.FramelessWindowHint)
            screen = QApplication.primaryScreen().availableGeometry()
            self.setGeometry(0, 0, screen.width(), screen.height())
            self.setStyleSheet("background-color: #050510;")

            self.stacked_widget = QStackedWidget(self)
            self.stacked_widget.setStyleSheet("background-color: black;")

            self.stacked_widget.addWidget(InitialScreen())        # 0 - voice home
            self.stacked_widget.addWidget(MessageScreen())        # 1 - old chat
            self.stacked_widget.addWidget(FuturisticChatScreen()) # 2 - futuristic chat
            self.stacked_widget.addWidget(VisionScreen())         # 3 - camera / hand tracking

            self.setMenuWidget(CustomTopBar(self, self.stacked_widget))
            self.setCentralWidget(self.stacked_widget)
            self._mini_assistant = MiniAssistantWidget(self)
            print("[MainWindow] Created successfully")

        except Exception as e:
            import traceback
            print(f"[MainWindow ERROR] {e}")
            traceback.print_exc()

    def changeEvent(self, event):
        super().changeEvent(event)
        if not hasattr(self, "_mini_assistant"):
            return
        if self.isMinimized():
            QTimer.singleShot(0, self._show_mini_assistant)
        else:
            self._mini_assistant.hide()

    def _show_mini_assistant(self):
        if self.isMinimized():
            self._mini_assistant.show_at_screen_edge()

    def closeEvent(self, event):
        global _shared_video, _file_poller
        if hasattr(self, "_mini_assistant"):
            self._mini_assistant.hide()
        if _shared_video:
            _shared_video.stop()
        if _file_poller:
            _file_poller.stop()
        event.accept()


# ----------------------------
# Entry Point
# ----------------------------
def GraphicalUserInterface():
    app = QApplication.instance() or QApplication(sys.argv)
    window = MainWindow()
    window.show()
    app.exec_()


if __name__ == "__main__":
    GraphicalUserInterface() 
