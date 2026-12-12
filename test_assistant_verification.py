"""Offline, side-effect-safe verification for Jarvis latency and routing changes."""

import os
import sys
import tempfile
import types
import unittest
from concurrent.futures import Future
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from Backend import AppControl, Chatbot, QueryRouter, VoiceEmotion
from Backend.AppControl import AppController, parse_app_control_command, plan_app_task
from Backend.Automation import CloseApp
from Backend.VoiceRuntime import PrefixedAudioStream, race_transcripts, short_voice_response, should_speak
from Frontend.Vision import VisionScreen, mp as vision_mediapipe
from PyQt5.QtWidgets import QApplication


class ImmediateExecutor:
    """A completed-future executor used to verify STT selection without audio."""

    def submit(self, function, *args):
        future = Future()
        try:
            future.set_result(function(*args))
        except Exception as exc:
            future.set_exception(exc)
        return future


class RoutingVerification(unittest.TestCase):
    def test_feature_routes_and_difficult_boundaries(self):
        cases = (
            ("What is photosynthesis?", QueryRouter.INTENT_GENERAL),
            ("How does gravity work?", QueryRouter.INTENT_GENERAL),
            ("Who was Albert Einstein?", QueryRouter.INTENT_GENERAL),
            ("Solve this friendship conflict calmly", QueryRouter.INTENT_GENERAL),
            ("Calculate the cooking time for a solar oven", QueryRouter.INTENT_GENERAL),
            ("I can't log in to my account", QueryRouter.INTENT_GENERAL),
            ("How do I explain the rule of law in a speech?", QueryRouter.INTENT_GENERAL),
            ("calculate 156 * 24", QueryRouter.INTENT_MATH),
            ("What is 12 times 8?", QueryRouter.INTENT_MATH),
            ("What is the square root of 2025?", QueryRouter.INTENT_MATH),
            ("What's the weather in Jaipur today?", QueryRouter.INTENT_REALTIME),
            ("What is the current gold price?", QueryRouter.INTENT_REALTIME),
            ("Who is the prime minister of India?", QueryRouter.INTENT_REALTIME),
            ("What is the best laptop for CAD under 80000?", QueryRouter.INTENT_REALTIME),
            ("Open notepad and type Hello world", QueryRouter.INTENT_AUTOMATION),
            ("Type hello in Notepad", QueryRouter.INTENT_AUTOMATION),
            ("Write hello in Word", QueryRouter.INTENT_AUTOMATION),
            ("Write a Python function to validate an email", QueryRouter.INTENT_CODE),
            ("Remind me to call mom at 7 pm", QueryRouter.INTENT_REMINDER),
            ("Generate an image of a blue dragon", QueryRouter.INTENT_IMAGE),
            ("What is on my screen?", QueryRouter.INTENT_SCREEN),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(QueryRouter.ClassifyQueryOffline(query).intent, expected)

    def test_easy_and_live_queries_do_not_pay_for_a_second_router_call(self):
        with patch.object(QueryRouter, "_call_cohere_router") as second_router:
            self.assertEqual(QueryRouter.ClassifyQuery("What is photosynthesis?").intent, "general")
            self.assertEqual(QueryRouter.ClassifyQuery("What is the current gold price?").intent, "realtime")
            second_router.assert_not_called()

    def test_explicit_cohere_override_remains_available(self):
        with patch.object(QueryRouter, "COHERE_ROUTER_MODE", "always"):
            self.assertTrue(QueryRouter._should_ask_cohere("hello", QueryRouter.ClassifyQueryOffline("hello")))


class VoiceLatencyVerification(unittest.TestCase):
    def test_wake_preroll_is_read_before_live_audio(self):
        class FakeStream:
            def read(self, frame_count):
                return b"x" * (frame_count * 2)

        stream = PrefixedAudioStream(FakeStream(), b"abcd", sample_width=2)
        self.assertEqual(stream.read(2), b"abcd")
        self.assertEqual(stream.read(1), b"xx")

    def test_google_and_vosk_race_prefers_completed_google_result(self):
        self.assertEqual(
            race_transcripts(
                ImmediateExecutor(),
                lambda audio: "accurate cloud result",
                lambda audio: "fast local result",
                object(),
            ),
            "accurate cloud result",
        )

    def test_voice_emotion_analysis_uses_lightweight_numpy_path(self):
        import numpy as np

        sample_rate = 16000
        time_axis = np.arange(sample_rate, dtype=np.float32) / sample_rate
        audio = (0.08 * np.sin(2 * np.pi * 180 * time_axis) * 32767).astype(np.int16)
        result = VoiceEmotion.analyze_and_store(audio, sample_rate)
        self.assertIn(result, {"angry", "excited", "sad", "stressed", "calm", "neutral"})
        self.assertEqual(VoiceEmotion.get_current_emotion(), result)

    def test_voice_reply_is_short_and_chat_mode_does_not_start_tts(self):
        long_answer = " ".join(["This is a useful complete sentence."] * 12)
        spoken = short_voice_response(long_answer)
        self.assertLessEqual(len(spoken.split()), 65)
        self.assertIn("full answer is on screen", spoken.lower())

        self.assertFalse(should_speak("chat"))
        self.assertTrue(should_speak("voice"))
        self.assertFalse(should_speak("voice", speak=False))

    def test_vision_screen_constructs_without_opening_camera(self):
        app = QApplication.instance() or QApplication([])
        screen = VisionScreen()
        self.assertIsNone(screen.worker)
        self.assertEqual(screen.toggle_button.text(), "START CAMERA")
        self.assertEqual(screen.model_label.text(), "ROBOT / R-01")
        screen.model_buttons["jet"].click()
        self.assertEqual(screen.model_label.text(), "JET / F-04")
        screen.close()
        self.assertIsNotNone(app)


class AppControlVerification(unittest.TestCase):
    def test_compound_app_task_is_planned_without_executing_it(self):
        self.assertEqual(
            plan_app_task("open notepad and type Hello world"),
            ["open notepad", 'type "Hello world" in notepad'],
        )
        self.assertEqual(
            plan_app_task("type hello in Notepad"),
            ['type "hello" in Notepad'],
        )
        self.assertIsNone(plan_app_task("write a Python function to validate email"))

    def test_unicode_text_and_coordinates_are_sent_to_mocked_controls(self):
        with patch.object(AppController, "write_text", return_value=True) as write:
            result = parse_app_control_command('type "नमस्ते Jarvis" in Notepad')
            self.assertIn("Typed the requested text", result)
            write.assert_called_once_with("नमस्ते Jarvis", app_name="Notepad")

        with patch.object(AppController, "click", return_value=True) as click:
            self.assertEqual(parse_app_control_command("click at 120, 240"), "Clicked.")
            click.assert_called_once_with(120, 240)

    def test_close_app_uses_controller_for_chrome_too(self):
        with patch.object(AppController, "close_app", return_value=True) as close_app:
            self.assertTrue(CloseApp("Chrome"))
            close_app.assert_called_once_with("chrome")


class VisionSceneVerification(unittest.TestCase):
    def test_mediapipe_native_hand_graph_initializes(self):
        import numpy as np

        self.assertIsNotNone(vision_mediapipe)
        hands = vision_mediapipe.solutions.hands.Hands(max_num_hands=2)
        try:
            result = hands.process(np.zeros((480, 640, 3), dtype=np.uint8))
        finally:
            hands.close()
        self.assertIsNone(result.multi_hand_landmarks)

    def test_three_scene_renders_and_hand_controls_switch_models(self):
        import shutil
        from pathlib import Path

        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.support.ui import WebDriverWait

        chrome_candidates = (
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        )
        chrome_path = next((path for path in chrome_candidates if os.path.isfile(path)), None)
        if chrome_path is None and shutil.which("chrome") is None:
            self.skipTest("Chrome is not installed")

        options = Options()
        options.add_argument("--headless=new")
        options.add_argument("--allow-file-access-from-files")
        options.add_argument("--enable-webgl")
        options.add_argument("--enable-unsafe-swiftshader")
        options.add_argument("--window-size=1120,720")
        if chrome_path:
            options.binary_location = chrome_path

        browser = webdriver.Chrome(options=options)
        try:
            html_path = Path(__file__).parent / "Frontend" / "Files" / "Vision3D.html"
            browser.get(html_path.resolve().as_uri())
            WebDriverWait(browser, 20).until(
                lambda driver: driver.execute_script(
                    "return typeof window.getVisionDiagnostics === 'function'"
                )
            )

            desktop = browser.execute_script("return window.getVisionDiagnostics()")
            self.assertFalse(desktop["contextLost"])
            self.assertGreater(desktop["robotParts"], 0)
            self.assertGreater(desktop["jetParts"], 0)
            self.assertGreater(desktop["blueprintPixels"], 0)
            browser.save_screenshot(os.path.join(tempfile.gettempdir(), "vision-blueprint-desktop.png"))

            browser.execute_script(
                "window.selectModel('jet');"
                "window.setHandState(.82,.32,.025,'PINCH',1);"
            )
            switched = browser.execute_script("return window.getVisionDiagnostics()")
            self.assertEqual(switched["model"], "jet")
            self.assertFalse(switched["robotVisible"])
            self.assertTrue(switched["jetVisible"])
            self.assertGreater(switched["blueprintPixels"], 0)

            browser.set_window_size(390, 844)
            mobile = browser.execute_script("return window.getVisionDiagnostics()")
            self.assertGreater(mobile["canvasWidth"], 0)
            self.assertGreater(mobile["canvasHeight"], 0)
            self.assertGreater(mobile["blueprintPixels"], 0)
            browser.save_screenshot(os.path.join(tempfile.gettempdir(), "vision-blueprint-mobile.png"))
        finally:
            browser.quit()


class ModelAndSpeechProviderVerification(unittest.TestCase):
    def test_chat_completion_flow_with_mocked_provider(self):
        from types import SimpleNamespace

        response = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="The answer is 42."))]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=MagicMock(return_value=response))
            )
        )
        with (
            patch.object(Chatbot, "get_system_prompt", return_value="test system prompt"),
            patch.object(Chatbot, "_is_chat_mode", return_value=True),
            patch.object(Chatbot, "load_messages", return_value=[]),
            patch.object(Chatbot, "save_messages") as save_messages,
            patch.object(Chatbot, "get_client", return_value=client),
        ):
            self.assertEqual(Chatbot.ChatBot("What is 6 times 7?"), "The answer is 42.")
            save_messages.assert_called_once()
            request = client.chat.completions.create.call_args.kwargs
            self.assertEqual(request["max_tokens"], 1400)

    def test_deepgram_speed_setting_is_sent_without_network(self):
        from Backend import TextToSpeech

        response = MagicMock()
        response.content = b"mock audio"
        response.headers = {"Content-Type": "audio/mpeg"}
        with tempfile.TemporaryDirectory() as temporary_directory:
            speech_path = os.path.join(temporary_directory, "speech.mp3")
            with (
                patch.object(TextToSpeech, "DEEPGRAM_API_KEY", "test-key"),
                patch.object(TextToSpeech, "DATA_DIR", temporary_directory),
                patch.object(TextToSpeech, "SPEECH_FILE_PATH", speech_path),
                patch.object(TextToSpeech._tts_http, "post", return_value=response) as post,
            ):
                self.assertTrue(TextToSpeech.DeepgramTextToAudioFile("Hello there."))
                self.assertTrue(os.path.isfile(speech_path))
                self.assertEqual(
                    post.call_args.kwargs["params"]["speed"],
                    TextToSpeech.DEEPGRAM_TTS_SPEED,
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
