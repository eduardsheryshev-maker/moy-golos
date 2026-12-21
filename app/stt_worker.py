"""Слух программы (Whisper): переводит звук обратно в текст, чтобы сверить его с фразой. Работает на процессоре."""
import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")
import razgon  # noqa: E402
from worker_io import channel, serve  # noqa: E402

send = channel()
razgon.ahead("stt")
model = None


def explain(e) -> str:
    t = f"{type(e).__name__} {e}".lower()
    if isinstance(e, MemoryError) or "allocate memory" in t or "bad allocation" in t:
        return "memory"
    if isinstance(e, ImportError):
        return "no_python"
    if "localentrynotfound" in t or "offline" in t:
        return "no_model"
    return "fail"


def load(_=None):
    global model
    if model is None:
        from faster_whisper import WhisperModel
        model = WhisperModel(os.environ.get("MOY_GOLOS_STT", "small"), device="cpu", compute_type="int8",
                             cpu_threads=min(4, os.cpu_count() or 4))
    return {}


def hear(m):
    load()
    segments, _ = model.transcribe(m["file"], language="ru", beam_size=m.get("beam", 3), condition_on_previous_text=False,
                                   without_timestamps=True, no_speech_threshold=0.9)
    return {"text": " ".join(s.text.strip() for s in segments)}


serve({"load": load, "hear": hear}, send, explain, lambda do: razgon.loaded() if do == "load" else razgon.remember("stt"))
