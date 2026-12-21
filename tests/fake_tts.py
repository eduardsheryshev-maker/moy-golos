"""Подменная озвучка для тестов: вместо речи гудок нужной длины. Поведение задаёт сам текст."""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import numpy as np  # noqa: E402

import audiokit  # noqa: E402

tries = {}
for line in sys.stdin.buffer:
    m = json.loads(line)
    r = {"id": m["id"], "ok": True}
    if m["do"] == "speakers":
        r["alike"] = 0.98
    if m["do"] == "say":
        t = m["text"]
        n = tries[t] = tries.get(t, 0) + 1
        time.sleep(float(os.environ.get("FAKE_SLOW", "0.02")))
        if "НЕТ ПАМЯТИ" in t:
            r = {"id": m["id"], "ok": False, "error": "gpu_memory", "detail": ""}
        elif "ПАДЕНИЕ" in t:
            os._exit(3)
        else:
            s = len(t) / 15
            audiokit.write(m["out"], 0.1 * np.sin(np.arange(int(s * audiokit.SR)) * 0.05).astype(np.float32))
            said = t.replace(" не ", " ") if "ВСЕГДА" in t or ("СПЕРВА" in t and n == 1) else t
            Path(m["out"] + ".txt").write_text(said, encoding="utf-8")
            r.update(seconds=round(s, 2), took=0.02, cut=False)
    print(json.dumps(r), flush=True)
