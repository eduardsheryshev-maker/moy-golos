"""Общение рабочего процесса с программой: по строке JSON в каждую сторону.
Библиотеки пишут в stdout что попало, поэтому настоящий stdout прячем, а fd 1 отдаём журналу."""
import json
import os
import sys


def channel():
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    def send(**m):
        out.write(json.dumps(m, ensure_ascii=False) + "\n")
        out.flush()

    return send


def serve(handlers: dict, send, explain=lambda e: "fail", after=lambda do: None):
    for line in sys.stdin.buffer:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        try:
            send(id=m["id"], ok=True, **(handlers[m["do"]](m) or {}))
            after(m["do"])
        except Exception as e:  # noqa: BLE001 — процесс живёт дальше, причину показывает программа
            import traceback
            traceback.print_exc()
            sys.stderr.flush()
            send(id=m["id"], ok=False, error=explain(e), detail=f"{type(e).__name__}: {e}"[:400])
