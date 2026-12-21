"""Озвучка (Qwen3-TTS). Живёт отдельным процессом: загрузка долгая, а при сбое видеокарты падает он, а не программа."""
import os
import sys
import time

os.environ.setdefault("HF_HUB_OFFLINE", "1")
import razgon  # noqa: E402
from worker_io import channel, serve  # noqa: E402

send = channel()
razgon.ahead("tts")
import numpy as np  # noqa: E402

import audiokit  # noqa: E402

MODEL = os.environ.get("MOY_GOLOS_MODEL", "Qwen/Qwen3-TTS-12Hz-0.6B-Base")
model = None


def explain(e) -> str:
    t = f"{type(e).__name__} {e}".lower()
    if "out of memory" in t and "cuda" in t:
        return "gpu_memory"
    if isinstance(e, MemoryError) or "failed to allocate" in t or "paging file" in t or "1455" in t:
        return "memory"
    if "not compiled with cuda" in t or "no kernel image" in t or "nvidia" in t or "cuda" in t:
        return "no_gpu"
    if isinstance(e, ImportError):
        return "no_python"
    if "localentrynotfound" in t or "offline" in t or "couldn't connect" in t or "not a local folder" in t:
        return "no_model"
    if isinstance(e, OSError) and e.errno == 28:
        return "disk_full"
    return "fail"


def warm_disk():
    """Читаем файлы модели подряд: на обычном жёстком диске это в несколько раз быстрее, чем кусками вразнобой."""
    try:
        from huggingface_hub import snapshot_download
        root = MODEL if os.path.isdir(MODEL) else snapshot_download(MODEL, local_files_only=True)
        for folder, _dirs, files in os.walk(root):
            for f in files:
                with open(os.path.join(folder, f), "rb", buffering=0) as h:
                    while h.read(16 << 20):
                        pass
    except Exception as e:  # noqa: BLE001 — это только ускорение, о настоящей ошибке скажет загрузка
        print("warm_disk", e, file=sys.stderr)


def load(_=None):
    global model
    if model is not None:
        return {}
    t = time.time()
    import torch
    if sys.platform != "darwin" and not torch.cuda.is_available():
        raise RuntimeError("CUDA is not available")
    import transformers.modeling_utils as mu
    mu.caching_allocator_warmup = lambda *a, **k: None  # иначе на карте 6 ГБ падает при загрузке
    from faster_qwen3_tts import FasterQwen3TTS
    warm_disk()
    print("подготовка", round(time.time() - t, 1), file=sys.stderr, flush=True)
    m = FasterQwen3TTS.from_pretrained(MODEL, dtype="bfloat16", max_seq_len=1024)
    model = m
    print("загрузка", round(time.time() - t, 1), file=sys.stderr, flush=True)
    return {"seconds": round(time.time() - t, 1)}


def say(m):
    load()
    import torch
    torch.manual_seed(m["seed"])
    exact = m.get("mode") == "exact" and m.get("ref_text")
    kw = {"ref_text": m["ref_text"]} if exact else {"xvec_only": True}
    t = time.time()
    audio, _sr = model.generate_voice_clone(
        text=m["text"], language=m.get("language", "Russian"), ref_audio=m["ref"],
        max_new_tokens=int(m["max_seconds"] * 12.5), temperature=m.get("temperature", 0.9), **kw)
    raw = np.asarray(audio[0], dtype=np.float32)
    a = audiokit.tidy(raw)
    if len(a) < audiokit.SR // 10:
        raise RuntimeError("empty audio")
    audiokit.write(m["out"], a)
    return {"seconds": round(len(a) / audiokit.SR, 2), "took": round(time.time() - t, 2),
            "cut": len(raw) / audiokit.SR >= m["max_seconds"] - 0.3}


def speakers(m):
    """Похожи ли куски записи друг на друга: наименьшее сходство голоса между ними."""
    load()
    a = audiokit.read(m["file"])
    n = 4 * audiokit.SR
    parts = [a[i:i + n] for i in range(0, len(a) - n // 2, n)][:5]
    if len(parts) < 2:
        return {"alike": 1.0}
    v, mean = [], np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mean_voice.npy"))  # без «среднего голоса» все похожи на всех
    for p in parts:
        e = model.model.create_voice_clone_prompt(ref_audio=(p, audiokit.SR), ref_text="", x_vector_only_mode=True)[0].ref_spk_embedding
        e = e.detach().float().cpu().numpy().flatten() - mean
        v.append(e / np.linalg.norm(e))
    return {"alike": round(float(min(v[i] @ v[j] for i in range(len(v)) for j in range(i))), 3)}


serve({"load": load, "say": say, "speakers": speakers}, send, explain, lambda do: razgon.loaded() if do == "load" else razgon.remember("tts"))
