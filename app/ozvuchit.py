"""Озвучить текст одной командой. Нужна чатам, у которых ещё не подключены инструменты «Мой голос»."""
import argparse
import sys
from pathlib import Path

import client


def read(path: str) -> str:
    b = Path(path).read_bytes()
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp1251")  # так сохраняют Блокнот и старый PowerShell


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    a = argparse.ArgumentParser(description="Озвучить текст программой «Мой голос»")
    a.add_argument("--file", help="файл с текстом; без него текст берётся из ввода")
    a.add_argument("--name", default="", help="название ролика")
    a.add_argument("--folder", default="", help="папка ролика")
    a.add_argument("--voice", default="", help="название голоса")
    a.add_argument("--chat", default="Чат", help="имя чата")
    a.add_argument("--redo", type=int, help="переозвучить одну фразу с этим номером")
    a.add_argument("--status", action="store_true", help="только показать, что с проектом")
    a.add_argument("--wait", type=float, default=3600, help="сколько секунд ждать")
    o = a.parse_args()
    try:
        folder = str(Path(o.folder).absolute()) if o.folder else ""
        text = read(o.file) if o.file else "" if o.status or o.redo else sys.stdin.buffer.read().decode("utf-8")
        if o.status or o.redo:
            pid = client.find(o.name, folder)["id"]
            if o.redo:
                client.redo(pid, o.redo, text, o.chat)
        else:
            pid = client.call("speak", {"text": text, "name": o.name, "folder": folder, "voice": o.voice, "chat": o.chat})["project"]
        p = client.wait(pid, 0 if o.status else o.wait)
        print(client.report(p))
        return 0 if p["job"] or (p["ready"] and not p["error"]) else 1
    except (client.Refused, OSError, UnicodeDecodeError) as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
