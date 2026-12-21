"""Где лежат Python, модели и свободный порт. Свои пути пишутся в runtime/config.json, его ставит «Установка»."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8766
VERSION = "1.0"


def load() -> dict:
    env = ROOT / "runtime" / "env"
    py = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    c = {"tts_python": str(py), "stt_python": str(py), "tts_script": str(ROOT / "app" / "tts_worker.py"),
         "stt_script": str(ROOT / "app" / "stt_worker.py"), "hf_home": str(ROOT / "runtime" / "models"),
         "model": "Qwen/Qwen3-TTS-12Hz-0.6B-Base", "stt_model": "small", "mode": "exact"}
    f = Path(os.environ.get("MOY_GOLOS_CONFIG") or ROOT / "runtime" / "config.json")
    if f.exists():
        c.update(json.loads(f.read_text(encoding="utf-8-sig")))
    return c


def worker_env(c: dict) -> dict:
    return {**os.environ, "HF_HOME": c["hf_home"], "HF_HUB_OFFLINE": "1", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
            "PYTHONPATH": str(ROOT / "app"), "MOY_GOLOS_MODEL": c["model"], "MOY_GOLOS_STT": c["stt_model"],
            "TOKENIZERS_PARALLELISM": "false", "OMP_NUM_THREADS": "4",
            "CT2_PACKED_GEMM": "0"}  # иначе проверка речи держит лишние 2 ГБ памяти без выигрыша в скорости


NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
