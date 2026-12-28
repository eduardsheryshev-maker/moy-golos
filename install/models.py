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

# Проверенные выпуски: если автор модели или взломщик поменяет файлы, установка возьмёт прежние
PINNED = {"Qwen/Qwen3-TTS-12Hz-0.6B-Base": "5d83992436eae1d760afd27aff78a71d676296fc",
          "Systran/faster-whisper-small": "536b0662742c02347bc0e980a01041f333bce120"}

for title, repo in (("Модель голоса, 2,4 ГБ", c["model"]), ("Проверка речи, 0,5 ГБ", f"Systran/faster-whisper-{c['stt_model']}")):
    print(title, flush=True)
    for k in range(5):
        try:
            at = Path(snapshot_download(repo, revision=PINNED.get(repo)))
            if repo in PINNED:  # без интернета библиотеки ищут выпуск main, указываем им проверенный
                main = at.parent.parent / "refs" / "main"
                main.parent.mkdir(exist_ok=True)
                main.write_text(PINNED[repo], encoding="utf-8")
            break
        except Exception as e:  # noqa: BLE001
            if k == 4:
                print(f"Не скачалось: {e}")
                sys.exit(1)
            print("Связь прервалась, продолжаю…", flush=True)
            time.sleep(3 * (k + 1))
