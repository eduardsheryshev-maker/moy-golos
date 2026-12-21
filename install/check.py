"""Конец установки: видеокарта считает, библиотеки целы. Код 2 — дело в видеокарте, 1 — установилось не всё."""
import sys

try:
    import torch
    import fastapi, uvicorn, soundfile, sklearn.metrics  # noqa: E401, F401
    from faster_qwen3_tts import FasterQwen3TTS  # noqa: F401
    from faster_whisper import WhisperModel, decode_audio  # noqa: F401
    from transformers import AutoModel, GenerationMixin  # noqa: F401
    import numpy as np
    import io
    b = io.BytesIO()
    soundfile.write(b, np.zeros(16000, "float32"), 16000, format="WAV")
    b.seek(0)
    assert len(decode_audio(b)) == 16000
except Exception as e:  # noqa: BLE001
    print(f"{type(e).__name__}: {e}")
    sys.exit(1)
try:
    x = torch.ones(8, 8, device="cuda")
    assert (x @ x).sum().item() == 512
except Exception as e:  # noqa: BLE001
    print(f"{type(e).__name__}: {e}")
    sys.exit(2)
