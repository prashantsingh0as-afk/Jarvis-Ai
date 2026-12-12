"""Small, side-effect-free helpers used by the real-time voice path."""

from concurrent.futures import FIRST_COMPLETED, wait
import re


class PrefixedAudioStream:
    """Feed recent wake-detector audio before reading the live microphone."""

    def __init__(self, stream, prefix, sample_width):
        self._stream = stream
        self._prefix = prefix
        self._sample_width = sample_width

    def read(self, frame_count, exception_on_overflow=True):
        needed = frame_count * self._sample_width
        head = self._prefix[:needed]
        self._prefix = self._prefix[len(head):]
        missing = needed - len(head)
        if missing <= 0:
            return head
        more_frames = (missing + self._sample_width - 1) // self._sample_width
        try:
            tail = self._stream.read(more_frames, exception_on_overflow=exception_on_overflow)
        except TypeError:
            tail = self._stream.read(more_frames)
        return head + tail

    def close(self):
        return self._stream.close()

    def __getattr__(self, name):
        return getattr(self._stream, name)


def race_transcripts(executor, google_recognizer, local_recognizer, audio):
    """Return the first reliable result, preferring Google if both finish together."""
    google_future = executor.submit(google_recognizer, audio)
    local_future = executor.submit(local_recognizer, audio)
    done, pending = wait((google_future, local_future), return_when=FIRST_COMPLETED)

    def result_or_empty(future):
        try:
            return future.result() or ""
        except Exception:
            return ""

    if google_future in done:
        transcript = result_or_empty(google_future)
        if transcript:
            return transcript
    if local_future in done:
        transcript = result_or_empty(local_future)
        if transcript:
            return transcript

    if pending:
        wait(pending)
    if google_future.done():
        transcript = result_or_empty(google_future)
        if transcript:
            return transcript
    if local_future.done():
        transcript = result_or_empty(local_future)
        if transcript:
            return transcript
    return ""


def short_voice_response(text, max_words=55):
    """Keep voice replies brief while leaving the complete text answer on screen."""
    plain = re.sub(r"```.*?```", " code is visible on screen. ", str(text), flags=re.DOTALL)
    plain = re.sub(r"\s+", " ", plain).strip()
    words = plain.split()
    if len(words) <= max_words:
        return plain

    sentences = re.split(r"(?<=[.!?])\s+", plain)
    kept = []
    count = 0
    for sentence in sentences:
        sentence_words = sentence.split()
        if kept and count + len(sentence_words) > max_words:
            break
        if len(sentence_words) > max_words and not kept:
            kept = [" ".join(sentence_words[:max_words]).rstrip(",;:")]
            break
        kept.append(sentence)
        count += len(sentence_words)
        if count >= max_words:
            break
    summary = " ".join(kept).strip()
    if not summary.endswith((".", "!", "?")):
        summary += "."
    return summary + " The full answer is on screen."


def should_speak(mode, speak=True):
    """Only read answers aloud for voice interactions."""
    return bool(speak and str(mode or "").strip().lower() != "chat")
