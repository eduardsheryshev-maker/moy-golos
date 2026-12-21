"""Скачивает модель голоса и модель проверки речи. Если связь оборвалась, повторный запуск продолжит с того же места."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import config  # noqa: E402

c = config.load()
os.environ["HF_HOME"] = c["hf_home"]
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
from huggingface_hub import snapshot_download  # noqa: E402

for title, repo in (("Модель голоса, 2,4 ГБ", c["model"]), ("Проверка речи, 0,5 ГБ", f"Systran/faster-whisper-{c['stt_model']}")):
    print(title, flush=True)
    for k in range(5):
        try:
            snapshot_download(repo)
            break
        except Exception as e:  # noqa: BLE001
            if k == 4:
                print(f"Не скачалось: {e}")
                sys.exit(1)
            print("Связь прервалась, продолжаю…", flush=True)
            time.sleep(3 * (k + 1))
