"""
FaceEmotion.py

Real-time face emotion detection using OpenCV and deepface.
Runs on a background thread and scans faces every 5 seconds to minimize lag.
Detected emotions: happy, sad, angry, surprised, neutral, fearful, disgusted
"""

import threading
import time
import cv2
import numpy as np
from collections import deque
import os

# Try to import deepface, fallback to basic emotion detection
try:
    from deepface import DeepFace
    DEEPFACE_AVAILABLE = True
except ImportError:
    DEEPFACE_AVAILABLE = False
    print("[FaceEmotion] deepface not installed. Will use basic emotion detection.")


# Emotion state
_lock = threading.Lock()
_current_face_emotion = "neutral"
_current_face_confidence = 0.0
_emotion_history = deque(maxlen=10)  # Track last 10 detections
_last_scan_time = 0
_camera_active = False


def get_current_face_emotion() -> tuple:
    """Returns (emotion, confidence) tuple"""
    with _lock:
        return (_current_face_emotion, _current_face_confidence)


def is_camera_active() -> bool:
    """Check if camera is actively scanning"""
    global _camera_active
    return _camera_active


def is_detector_running() -> bool:
    return bool(_camera_active or (_detector_thread and _detector_thread.is_alive()))


def _get_cascade_path():
    """Find the OpenCV cascade file for face detection"""
    # Common paths for cascade files
    cascade_paths = [
        cv2.data.haarcascades + 'haarcascade_frontalface_default.xml',
        r'C:\opencv\data\haarcascades\haarcascade_frontalface_default.xml',
        r'haarcascade_frontalface_default.xml',
    ]
    
    for path in cascade_paths:
        if os.path.exists(path):
            return path
    
    # Fallback to OpenCV's default
    return cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'


def _basic_emotion_detection(face_img: np.ndarray) -> str:
    """Basic emotion detection using image properties when deepface is not available"""
    try:
        # Convert to grayscale for analysis
        gray = cv2.cvtColor(face_img, cv2.COLOR_BGR2GRAY)
        
        # Calculate basic metrics
        brightness = np.mean(gray)
        contrast = np.std(gray)
        
        # Simple heuristics (can be improved)
        if brightness > 150:
            return "happy"  # Brighter faces often smile
        elif brightness < 80 and contrast < 20:
            return "sad"
        elif contrast > 80:
            return "angry"
        else:
            return "neutral"
    except Exception as e:
        print(f"[FaceEmotion] Basic detection error: {e}")
        return "neutral"


def _detect_emotion_deepface(face_img: np.ndarray) -> str:
    """Detect emotion using deepface library"""
    try:
        # DeepFace expects BGR image
        result = DeepFace.analyze(
            img_path=face_img,
            actions=['emotion'],
            enforce_detection=False,
            silent=True,
            detector_backend='opencv'
        )
        
        if result and len(result) > 0:
            emotions = result[0].get('emotion', {})
            if emotions:
                # Get emotion with highest confidence
                dominant_emotion = max(emotions, key=emotions.get)
                confidence = emotions[dominant_emotion] / 100.0
                
                with _lock:
                    global _current_face_confidence
                    _current_face_confidence = confidence
                
                return dominant_emotion
        
        return "neutral"
    except Exception as e:
        print(f"[FaceEmotion] DeepFace error: {e}")
        return "neutral"


def _process_frame(frame: np.ndarray) -> str:
    """Process a single camera frame and detect faces/emotions"""
    try:
        # Load cascade classifier
        face_cascade = cv2.CascadeClassifier(_get_cascade_path())
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        
        # Detect faces
        faces = face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(30, 30)
        )
        
        if len(faces) == 0:
            return "neutral"
        
        # Get the largest face (assuming it's the main person)
        largest_face = max(faces, key=lambda f: f[2] * f[3])
        x, y, w, h = largest_face
        
        # Extract face region
        face_roi = frame[y:y+h, x:x+w]
        
        if face_roi.size == 0:
            return "neutral"
        
        # Detect emotion
        if DEEPFACE_AVAILABLE:
            emotion = _detect_emotion_deepface(face_roi)
        else:
            emotion = _basic_emotion_detection(face_roi)
        
        return emotion
    
    except Exception as e:
        print(f"[FaceEmotion] Frame processing error: {e}")
        return "neutral"


def _camera_scan_loop():
    """Background thread that periodically scans camera for emotion"""
    global _camera_active, _current_face_emotion, _last_scan_time
    
    cap = None
    try:
        # Open camera
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            print("[FaceEmotion] Could not open camera")
            return
        
        # Set camera properties for better performance
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
        cap.set(cv2.CAP_PROP_FPS, 10)
        
        _camera_active = True
        print("[FaceEmotion] Camera emotion scanning started (every 5 seconds)")
        
        while _camera_active:
            current_time = time.time()
            
            # Only scan every 5 seconds to reduce lag
            if current_time - _last_scan_time >= 5:
                try:
                    ret, frame = cap.read()
                    if ret:
                        emotion = _process_frame(frame)
                        
                        with _lock:
                            _current_face_emotion = emotion
                            _emotion_history.append(emotion)
                        
                        print(f"[FaceEmotion] Detected: {emotion}")
                        _last_scan_time = current_time
                except Exception as e:
                    print(f"[FaceEmotion] Scan error: {e}")
            
            time.sleep(0.5)  # Light sleep to prevent CPU spin
    
    except Exception as e:
        print(f"[FaceEmotion] Camera error: {e}")
    
    finally:
        _camera_active = False
        if cap:
            cap.release()
        print("[FaceEmotion] Camera emotion scanning stopped")


_detector_thread = None


def start_face_emotion_detector():
    """Start the background face emotion detection thread"""
    global _detector_thread, _camera_active
    
    if _camera_active or (_detector_thread and _detector_thread.is_alive()):
        print("[FaceEmotion] Detector already running")
        return
    
    print("[FaceEmotion] Starting detector...")
    _detector_thread = threading.Thread(target=_camera_scan_loop, daemon=True)
    _detector_thread.start()


def stop_face_emotion_detector(timeout=6.0):
    """Stop scanning and wait briefly for the camera handle to be released."""
    global _camera_active, _detector_thread
    _camera_active = False
    print("[FaceEmotion] Stopping detector...")
    thread = _detector_thread
    if thread and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=max(0.0, timeout))
    if thread and not thread.is_alive():
        _detector_thread = None
    return not bool(thread and thread.is_alive())


def get_emotion_string() -> str:
    """Get a readable emotion string with emoji for GUI display"""
    emotion, confidence = get_current_face_emotion()
    
    emoji_map = {
        "happy": "😊",
        "sad": "😢",
        "angry": "😠",
        "surprised": "😲",
        "neutral": "😐",
        "fearful": "😨",
        "disgusted": "🤢"
    }
    
    emoji = emoji_map.get(emotion, "😐")
    conf_str = f"{confidence*100:.0f}%" if confidence > 0 else ""
    
    return f"{emoji} {emotion.capitalize()} {conf_str}".strip()


def get_most_common_emotion() -> str:
    """Return the most common emotion from recent history"""
    if not _emotion_history:
        return "neutral"
    
    # Count occurrences
    emotion_counts = {}
    for emotion in _emotion_history:
        emotion_counts[emotion] = emotion_counts.get(emotion, 0) + 1
    
    return max(emotion_counts, key=emotion_counts.get)


# Auto-detect and install deepface if available
def ensure_deepface():
    """Try to ensure deepface is installed"""
    global DEEPFACE_AVAILABLE
    
    if DEEPFACE_AVAILABLE:
        return True
    
    try:
        import subprocess
        import sys
        print("[FaceEmotion] Installing deepface...")
        subprocess.check_call([
            sys.executable, "-m", "pip", "install", "-q", 
            "deepface", "tensorflow"
        ])
        from deepface import DeepFace  # noqa
        DEEPFACE_AVAILABLE = True
        print("[FaceEmotion] deepface installed successfully")
        return True
    except Exception as e:
        print(f"[FaceEmotion] Could not install deepface: {e}")
        return False


if __name__ == "__main__":
    # Test the emotion detector
    ensure_deepface()
    start_face_emotion_detector()
    
    try:
        for _ in range(60):
            emotion_str = get_emotion_string()
            print(f"Current emotion: {emotion_str}")
            time.sleep(1)
    finally:
        stop_face_emotion_detector()
