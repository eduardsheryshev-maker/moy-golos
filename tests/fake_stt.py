import json
import os
import sys
from pathlib import Path

for line in sys.stdin.buffer:
    m = json.loads(line)
    r = {"id": m["id"], "ok": True}
    if os.environ.get("FAKE_DEAF"):
        r = {"id": m["id"], "ok": False, "error": "no_model", "detail": ""}
    elif m["do"] == "hear":
        f = Path(m["file"] + ".txt")
        r["text"] = f.read_text(encoding="utf-8") if f.exists() else "Проверочная запись голоса."
    print(json.dumps(r), flush=True)
