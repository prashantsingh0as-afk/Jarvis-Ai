import face_recognition
import cv2
import numpy as np
import os
import time

def load_owner():
    image_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "known_faces", "owner.jpg")
    image_path = os.path.normpath(image_path)
    
    if not os.path.exists(image_path):
        print("Error: owner.jpg nahi mili!")
        return None
    
    image_bgr = cv2.imread(image_path)
    if image_bgr is None:
        print("Error: Image load nahi hui!")
        return None
    
    image_rgb = np.ascontiguousarray(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB), dtype=np.uint8)
    
    face_locations = face_recognition.face_locations(image_rgb)
    print(f"Face locations found: {face_locations}")
    
    if not face_locations:
        print("Error: Photo mein koi face nahi mila!")
        return None
    
    encoding = face_recognition.face_encodings(image_rgb, known_face_locations=face_locations)
    
    if not encoding:
        print("Error: Encoding nahi bani!")
        return None
    
    print("Owner photo successfully loaded!")
    return encoding[0]


def authenticate_owner():
    owner_encoding = load_owner()
    if owner_encoding is None:
        return False

    video = cv2.VideoCapture(0)
    if not video.isOpened():
        print("[FaceAuth] Camera nahi khuli! Skipping auth.")
        return True  # fallback: allow if no camera

    print("Max: Authenticating... Please look at the camera")

    authenticated = False
    attempts = 0
    max_attempts = 150

    while attempts < max_attempts:
        ret, frame = video.read()
        if not ret:
            break

        small_frame = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
        rgb_frame = np.ascontiguousarray(
            cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB), dtype=np.uint8
        )

        face_locations = face_recognition.face_locations(rgb_frame)
        face_encodings = face_recognition.face_encodings(rgb_frame, face_locations)

        for face_encoding in face_encodings:
            distance = face_recognition.face_distance([owner_encoding], face_encoding)[0]
            if distance < 0.5:
                authenticated = True
                print("Max: Owner verified! Welcome back!")
                break

        # ✅ NO cv2.imshow() — silent background auth
        # Progress print karo instead
        if attempts % 30 == 0:
            print(f"[FaceAuth] Scanning... attempt {attempts}/{max_attempts}")

        if authenticated:
            time.sleep(0.5)
            break

        attempts += 1

    video.release()
    cv2.destroyAllWindows()
    cv2.waitKey(1)  # ✅ flush all OpenCV window events

    if not authenticated:
        print("Max: Access Denied! Owner not recognized.")

    return authenticated


if __name__ == "__main__":
    result = authenticate_owner()
    print(f"Auth result: {result}")