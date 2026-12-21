"""Обращение к программе из чата: если она закрыта, запускаем её без окна."""
import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import config

DATA = Path(os.environ.get("MOY_GOLOS_DATA") or config.ROOT / "dannye")
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # прокси из настроек сюда не нужен


class Refused(Exception):
    pass


def _port() -> int:
    try:
        return int((DATA / "port").read_text())
    except (OSError, ValueError):
        return int(os.environ.get("MOY_GOLOS_PORT", config.PORT))


def alive() -> str | None:
    url = f"http://127.0.0.1:{_port()}"
    try:
        with _open(url + "/api/health", timeout=3) as r:
            m = json.load(r)
            return url if m.get("app") == "moy-golos" and Path(m["data"]) == DATA else None
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return None


def ensure(wait: float = 240) -> str:
    url = alive()
    if url:
        return url
    c = config.load()
    if not Path(c["tts_python"]).exists():
        raise Refused("Программа установлена не до конца. Запустите «Установка» ещё раз.")
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "logs").mkdir(exist_ok=True)
    kw = {"creationflags": 0x08000000 | 0x00000200} if sys.platform == "win32" else {"start_new_session": True}
    with open(DATA / "logs" / "start.log", "w", encoding="utf-8") as err:
        p = subprocess.Popen([c["tts_python"], str(config.ROOT / "app" / "server.py")], stdin=subprocess.DEVNULL, stdout=err, stderr=err,
                             env={**os.environ, "PYTHONUTF8": "1"}, close_fds=True, **kw)
    end = time.time() + wait
    while time.time() < end:
        time.sleep(0.3)
        url = alive()
        if url:
            return url
        if p.poll():  # ноль означает, что программу уже запускает кто-то другой: ждём её
            break
    raise Refused(f"Программа не запустилась. Причина записана в файле {DATA / 'logs' / 'start.log'}.")


def call(path: str, body: dict | None = None) -> dict:
    url = ensure()
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    r = urllib.request.Request(f"{url}/api/{path}", data=data, headers={"Content-Type": "application/json"})
    try:
        with _open(r, timeout=120) as a:
            return json.load(a)
    except urllib.error.HTTPError as e:
        try:
            m = json.load(e)
            text = ". ".join(x for x in (m.get("title"), m.get("what")) if x)
        except ValueError:
            text = f"Ошибка {e.code}"
        raise Refused(text) from None
    except OSError as e:
        raise Refused("Программа перестала отвечать. Повторите.") from e


def find(name: str = "", folder: str = "") -> dict:
    s = call("state")
    norm = lambda x: os.path.normcase(os.path.normpath(x))  # noqa: E731
    for p in s["projects"]:
        if (folder and norm(p["folder"]) == norm(folder)) or (name and not folder and p["name"].lower() == name.strip().lower()):
            return p
    raise Refused("Такого проекта нет. Есть: " + (", ".join(p["name"] for p in s["projects"][:20]) or "пока ни одного") + ".")


def wait(pid: str, seconds: float) -> dict:
    """Ждём конца озвучки, но не дольше seconds. Возвращает проект; job не пустой — ещё идёт."""
    end = time.time() + seconds
    while True:
        p = call(f"project/{pid}")
        if not p["job"] and p["voiced"] and (not p["ready"] or p["fullLost"]):  # фразы есть, общего файла нет
            try:
                call(f"project/{pid}/assemble", {})
                return call(f"project/{pid}")
            except Refused as e:
                p["error"] = {"title": "Фразы готовы, но общий файл не собрался", "what": str(e)}
                return p
        if not p["job"] or time.time() >= end:
            return p
        time.sleep(min(1.0, max(0.05, end - time.time())))


def report(p: dict) -> str:
    j = p["job"]
    if j:
        what = {"wait": "Ждёт очереди", "load": "Загружается модель голоса"}.get(j["stage"], f"Озвучено {j['done']} из {j['total']}")
        return f"Озвучка «{p['name']}» идёт. {what}{', осталось около ' + str(j['left']) + ' секунд' if j['left'] else ''}. Проверь ещё раз инструментом status."
    if p["error"]:
        return f"Озвучка «{p['name']}» остановилась. {p['error']['title']}. {p['error']['what']}"
    if not p["phrases"]:
        return f"В проекте «{p['name']}» пока нет текста."
    if not p["ready"]:
        left = sum(1 for x in p["phrases"] if x["todo"])
        return f"В проекте «{p['name']}» не озвучено фраз: {left} из {len(p['phrases'])}."
    f = Path(p["folder"])
    lines = [f"Готово: «{p['name']}», {p['full']['seconds']:.0f} секунд, фраз: {len(p['phrases'])}.", f"Весь текст: {f / 'ozvuchka.wav'}", f"Фразы: {f / 'Фразы'}"]
    bad = []
    for i, ph in enumerate(p["phrases"], 1):
        v = next(v for v in ph["versions"] if v["n"] == ph["cur"])
        if v["ok"] is False:
            bad.append(f"{i:02d}. {ph['text']} | услышано: {' '.join(w for w, _ in v['heard'])}")
    lines += ["Послушать нужно:"] + bad if bad else ["Все фразы совпали с текстом." if all(next(v for v in ph["versions"] if v["n"] == ph["cur"])["ok"] for ph in p["phrases"]) else "Звук с текстом не сверялся."]
    return "\n".join(lines)


def redo(pid: str, number: int, text: str = "", chat: str = "") -> None:
    p = call(f"project/{pid}")
    if not 1 <= number <= len(p["phrases"]):
        raise Refused(f"Фразы {number} нет, всего фраз: {len(p['phrases'])}.")
    call(f"project/{pid}/phrase/{p['phrases'][number - 1]['id']}/redo", {"text": text, "chat": chat})
