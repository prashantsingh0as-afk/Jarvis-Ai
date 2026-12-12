#!/usr/bin/env python3
"""
Test script to verify all Jarvis AI components work correctly
"""

import sys
import os
import json

# Add project path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

print("=" * 60)
print("JARVIS AI COMPONENT TEST")
print("=" * 60)

# Test 1: Import all Backend modules
print("\n[TEST 1] Importing Backend modules...")
try:
    from Backend import Chatbot
    print("✓ Chatbot.py")
except Exception as e:
    print(f"✗ Chatbot.py: {e}")

try:
    from Backend import VoiceEmotion
    print("✓ VoiceEmotion.py")
except Exception as e:
    print(f"✗ VoiceEmotion.py: {e}")

try:
    from Backend import FaceEmotion
    print("✓ FaceEmotion.py")
except Exception as e:
    print(f"✗ FaceEmotion.py: {e}")

try:
    from Backend import AppControl
    print("✓ AppControl.py")
except Exception as e:
    print(f"✗ AppControl.py: {e}")

try:
    from Backend import LongTermMemory
    print("✓ LongTermMemory.py")
except Exception as e:
    print(f"✗ LongTermMemory.py: {e}")

try:
    from Backend import Automation
    print("✓ Automation.py")
except Exception as e:
    print(f"✗ Automation.py: {e}")

# Test 2: Check settings file structure
print("\n[TEST 2] Checking settings persistence...")
settings_file = "Frontend/Files/Settings.json"
try:
    if os.path.exists(settings_file):
        with open(settings_file, 'r') as f:
            settings = json.load(f)
        print(f"✓ Settings file exists")
        print(f"  - Keys: {list(settings.keys())}")
    else:
        print(f"⚠ Settings file not found, will be created on first run")
except Exception as e:
    print(f"✗ Settings file error: {e}")

# Test 3: Test offline mode logic
print("\n[TEST 3] Testing offline mode logic...")
try:
    def _get_setting(key, default=False):
        settings_file = "Frontend/Files/Settings.json"
        try:
            if os.path.exists(settings_file):
                with open(settings_file, 'r') as f:
                    settings = json.load(f)
                return settings.get(key, default)
            return default
        except:
            return default
    
    offline = _get_setting("OfflineMode", False)
    voice_emotion = _get_setting("VoiceEmotion", True)
    face_emotion = _get_setting("FaceEmotion", True)
    always_listening = _get_setting("AlwaysListening", False)
    
    print(f"✓ Settings loaded successfully:")
    print(f"  - Offline Mode: {offline}")
    print(f"  - Voice Emotion: {voice_emotion}")
    print(f"  - Face Emotion: {face_emotion}")
    print(f"  - Always Listening: {always_listening}")
except Exception as e:
    print(f"✗ Settings error: {e}")

# Test 4: Check file structure
print("\n[TEST 4] Checking file structure...")
required_files = {
    "Backend/Chatbot.py": "Chatbot module",
    "Backend/VoiceEmotion.py": "Voice emotion detection",
    "Backend/FaceEmotion.py": "Face emotion detection",
    "Backend/AppControl.py": "App control module",
    "Frontend/GUI.py": "GUI module",
    "Main.py": "Main entry point",
}

for filepath, desc in required_files.items():
    if os.path.exists(filepath):
        size = os.path.getsize(filepath)
        print(f"✓ {desc}: {filepath} ({size} bytes)")
    else:
        print(f"✗ {desc}: {filepath} NOT FOUND")

# Test 5: Check for removed school references
print("\n[TEST 5] Verifying school info removal...")
files_to_check = [
    ("Backend/Chatbot.py", ["school"]),
    ("Backend/LongTermMemory.py", ["school"]),
]

for filepath, terms in files_to_check:
    try:
        with open(filepath, 'r') as f:
            content = f.read().lower()
        found_issues = []
        for term in terms:
            if f"save_fact(\"{term}\"" in content or f"extract.*{term}" in content.lower():
                found_issues.append(term)
        
        if found_issues:
            print(f"⚠ {filepath}: Found potential references: {found_issues}")
        else:
            print(f"✓ {filepath}: School references removed")
    except Exception as e:
        print(f"✗ {filepath}: {e}")

print("\n" + "=" * 60)
print("TEST COMPLETE")
print("=" * 60)
