"""Сервер программы. Слушает только этот компьютер, в интернет не ходит."""
import logging
import logging.handlers
import os
import re
import shutil
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

import razgon

razgon.ahead("server")  # до тяжёлых библиотек
import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

import audiokit
import chattext
import config
import platform_tools
import store
import textkit
from engine import Engine, voice_check
from store import Oops

WEB = config.ROOT / "web"
QUIET = 15 * 60  # без окна и без работы программа сама закрывается
log = logging.getLogger("golos")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
engine: Engine
drafts: dict[str, dict] = {}
last_call = time.time()
port = config.PORT


# ── защита и ошибки ──────────────────────────────────────────────────────────
@app.middleware("http")
async def guard(request: Request, call_next):
    """Чужой сайт в браузере не должен управлять программой."""
    global last_call
    ours = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origin = request.headers.get("origin")
    if request.headers.get("host") not in ours or (origin and origin.removeprefix("http://") not in ours) \
            or request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"title": "Запрос не от программы", "what": ""}, 403)
    last_call = time.time()
    try:
        r = await call_next(request)
    except Exception as e:  # noqa: BLE001
        log.exception(request.url.path)
        full = isinstance(e, OSError) and e.errno == 28
        return JSONResponse({"title": "Кончилось место на диске" if full else "Диск не отвечает" if isinstance(e, OSError) else "Что-то пошло не так",
                             "what": "Освободите место и повторите." if full else "Проверьте, что диск подключён, и повторите." if isinstance(e, OSError)
                             else "Закройте программу и откройте снова."}, 500)
    r.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'"
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r


@app.exception_handler(Oops)
async def on_oops(_, e: Oops):
    return JSONResponse({"title": e.title, "what": e.what}, e.code)


@app.exception_handler(audiokit.BadAudio)
async def on_audio(_, e):
    return JSONResponse({"title": str(e), "what": "Выберите другой файл."}, 400)


# ── что видит окно ───────────────────────────────────────────────────────────
def brief(p: dict) -> dict:
    return {"id": p["id"], "name": p["name"], "folder": p["folder"], "updated": p["updated"], "rev": p.get("rev", 0), "source": p.get("source", ""),
            "count": len(p["phrases"]), "ready": store.done(p), "seconds": p["full"]["seconds"] if store.done(p) else 0, "size": store.sizes(p)["all"],
            "listen": sum(1 for ph in p["phrases"] if (v := store.current(ph)) and v["ok"] is False), "voice": p["voice"],
            "gap": p["gap"], "para": p["para"]}


def full_view(p: dict) -> dict:
    job = engine.job_of(p["id"])
    return {**{k: p[k] for k in ("id", "name", "folder", "voice", "gap", "para", "text", "full", "updated")}, "rev": p.get("rev", 0), "source": p.get("source", ""),
            "ready": store.done(p), "voiced": store.voiced(p) and all(store.has_sound(p, ph) for ph in p["phrases"]), "sizes": store.sizes(p), "job": engine.view(job) if job else None, "error": engine.errors.get(p["id"]),
            "note": bool(p.get("note")), "fullLost": bool(p.get("full")) and not store.path_of(p, store.FULL).exists(),
            "phrases": [{"id": ph["id"], "text": ph["text"], "para": ph["para"], "cur": ph["cur"], "todo": bool(ph.get("todo")) or not store.has_sound(p, ph),
                         "versions": [{**v, "size": store.size(store.path_of(p, v["file"]))} for v in ph["versions"]]} for ph in p["phrases"]],
            "dropped": [{**v, "size": store.size(store.path_of(p, v["file"]))} for v in p.get("dropped", [])]}


_brief = {"rev": -1, "data": {}}


@app.get("/api/health")
def health():
    return {"app": "moy-golos", "version": config.VERSION, "pid": os.getpid(), "root": str(config.ROOT), "data": str(store.DATA)}


@app.get("/api/state")
def state(rev: int = -1):
    live = {"rev": store.rev, **engine.state()}
    if rev == store.rev:
        return live
    if _brief["rev"] != store.rev:
        r = store.rev
        used: dict[str, int] = {}
        ps = store.projects()
        for p in ps:
            for x in {(store.current(ph) or {}).get("voice") for ph in p["phrases"]} - {None}:
                used[x] = used.get(x, 0) + 1
        _brief.update(rev=r, data={"projects": [brief(p) for p in ps],
                                   "voices": [{**v, "size": store.size(store.voice_file(v["id"])), "used": used.get(v["id"], 0)} for v in store.voices()],
                                   "projectsDir": str(store.projects_dir()), "total": storage_total()})
    s = store.settings()
    return {**live, "rev": _brief["rev"], **_brief["data"], "settings": {k: v for k, v in s.items() if k not in ("chat_log", "root")}}


@app.post("/api/warm")
def warm():
    engine.warm()
    return {}


@app.post("/api/settings")
def settings(m: dict):
    clean = {}
    for k in ("gap", "para"):
        if k in m:
            clean[k] = pause(m[k])
    for k in ("check", "chats"):
        if k in m:
            clean[k] = bool(m[k])
    if m.get("theme") in ("dark", "light"):
        clean["theme"] = m["theme"]
    if "main_voice" in m:
        clean["main_voice"] = store.voice(m["main_voice"])["id"]
    if isinstance(m.get("draft"), dict):
        clean["draft"] = {k: str(m["draft"].get(k, ""))[:200_000] for k in ("text", "project", "voice", "done")}
    store.set_settings(quiet=set(clean) == {"draft"}, **clean)
    return {}


def pause(x) -> float:
    try:
        return round(min(5.0, max(0.0, float(x))), 2)
    except (TypeError, ValueError):
        raise Oops("Пауза должна быть числом", "Например, 0,3.") from None


# ── озвучка ──────────────────────────────────────────────────────────────────
@app.post("/api/split")
def split(m: dict):
    parts = textkit.split(str(m.get("text", "")))
    rate = 15.5  # знаков в секунду речи
    s = store.settings()
    pauses = sum(s["para"] if x["para"] else s["gap"] for x in parts[:-1])
    return {"phrases": len(parts), "chars": sum(len(x["text"]) for x in parts), "seconds": round(sum(len(x["text"]) for x in parts) / rate + pauses)}


@app.post("/api/speak")
def speak(m: dict):
    """Озвучить текст. Проект находится по id, папке или названию, а если его нет — создаётся."""
    chat = str(m.get("chat") or "").strip()[:80]
    s = store.settings()
    if chat and not s["chats"]:
        raise Oops("Озвучка из чатов выключена", "Включите её в программе «Мой голос» на странице «Чаты».", 403)
    parts = textkit.split(str(m.get("text", "")))
    if not parts:
        raise Oops("Текста нет", "Вставьте текст, который нужно озвучить.")
    if len(parts) > 1000:
        raise Oops("Текст слишком длинный", "Разделите его на части до тысячи фраз.")
    with store.lock:
        name, folder = str(m.get("name") or "").strip(), str(m.get("folder") or "").strip()
        if folder:
            folder = str(store.check_folder(folder))
        p = store.project(m["project"]) if m.get("project") else store.project_by(name, folder)
        vid = pick_voice(str(m.get("voice") or ""), p)
        if p and engine.job_of(p["id"]):
            raise Oops("Этот проект уже озвучивается", "Дождитесь конца или остановите озвучку.", 409)
        if not p:
            p = store.add_project(name or (Path(folder).name if folder else title(parts[0]["text"])), folder)
        p["voice"], p["text"], p["source"] = vid, textkit.clean(str(m["text"])), chat
        for k in ("gap", "para"):
            if m.get(k) is not None:
                p[k] = pause(m[k])
        store.set_text(p, parts, vid)
        if m.get("again"):
            for ph in p["phrases"]:
                ph["todo"] = True
        store.save(p)
        if chat:
            store.set_settings(chat_log=(s["chat_log"] + [{"chat": chat, "project": p["id"], "name": p["name"], "at": store.now()}])[-500:])
    job = engine.add(p["id"], chat=chat)
    return {"project": p["id"], "name": p["name"], "folder": p["folder"], "job": job["id"]}


def title(text: str) -> str:
    words, out = text.strip(" .!?…,:;—-«»\"").split(), ""
    for w in words:
        if len(out) + len(w) > 40:
            break
        out = f"{out} {w}".strip()
    return out.strip(" ,:;—-") or "Озвучка"


def pick_voice(asked: str, p: dict | None) -> str:
    vs = store.voices()
    if not vs:
        raise Oops("Сначала добавьте голос", "Страница «Голоса», кнопка «Добавить голос».")
    if asked:
        v = next((v for v in vs if v["id"] == asked or v["name"].lower() == asked.lower().strip()), None)
        if not v:
            raise Oops(f"Голоса «{asked}» нет", "Есть такие: " + ", ".join(v["name"] for v in vs) + ".", 404)
        return v["id"]
    ids = [v["id"] for v in vs]
    return next((x for x in ((p or {}).get("voice"), store.settings()["main_voice"], ids[0]) if x in ids))


@app.post("/api/stop")
def stop(m: dict):
    engine.stop(str(m.get("project", "")))
    return {}


def free(pid: str):
    if engine.job_of(pid):
        raise Oops("Проект сейчас озвучивается", "Дождитесь конца или остановите озвучку.", 409)


# ── проекты ──────────────────────────────────────────────────────────────────
@app.post("/api/projects")
def add_project(m: dict):
    return {"id": store.add_project(str(m.get("name", "")), str(m.get("folder", "")))["id"]}


@app.get("/api/project/{pid}")
def get_project(pid: str):
    return full_view(store.project(pid))


@app.post("/api/project/{pid}")
def change_project(pid: str, m: dict):
    with store.lock:
        free(pid)
        p = store.project(pid)
        if m.get("folder"):
            p = store.move_project(pid, str(m["folder"]))
        if "name" in m and str(m["name"]).strip():
            p["name"] = store.free_name(str(m["name"]).strip()[:120], [x["name"] for x in store.projects() if x["id"] != pid])
        if "gap" in m or "para" in m:
            for k in ("gap", "para"):
                if k in m:
                    p[k] = pause(m[k])
            store.assemble(p)
        store.save(p)
        return full_view(p)


@app.delete("/api/project/{pid}")
def drop_project(pid: str):
    with store.lock:
        free(pid)
        store.drop_project(pid)
    return {}


@app.post("/api/project/{pid}/again")
def again(pid: str):
    """Озвучить ещё раз всё целиком или только недоделанное."""
    with store.lock:
        free(pid)
        p = store.project(pid)
        p["voice"] = pick_voice("", p)
        store.save(p)
    engine.add(pid)
    return {}


@app.post("/api/project/{pid}/assemble")
def assemble(pid: str):
    with store.lock:
        free(pid)
        p = store.project(pid)
        store.layout(p)
        ok = store.assemble(p)
        store.save(p, touch=False)
        if ok:
            engine.errors.pop(pid, None)
    return {"ok": ok}


def phrase(p: dict, phid: str) -> dict:
    ph = next((x for x in p["phrases"] if x["id"] == phid), None)
    if not ph:
        raise Oops("Такой фразы уже нет", "", 404)
    return ph


@app.post("/api/project/{pid}/phrase/{phid}/redo")
def redo(pid: str, phid: str, m: dict):
    chat = str(m.get("chat") or "").strip()[:80]
    if chat and not store.settings()["chats"]:
        raise Oops("Озвучка из чатов выключена", "Включите её в программе «Мой голос» на странице «Чаты».", 403)
    with store.lock:
        free(pid)
        p = store.project(pid)
        ph = phrase(p, phid)
        text = " ".join(textkit.clean(str(m.get("text") or ph["text"])).split())
        if not textkit.split(text):
            raise Oops("Текста нет", "Напишите, что озвучить в этой фразе.")
        if len(text) > 2 * textkit.MAX_PHRASE:
            raise Oops("Фраза слишком длинная", "Разделите её на две в тексте проекта.")
        p["voice"] = pick_voice("", p)
        if text != ph["text"]:
            p["text"] = new_text(p, ph, text)
            ph["text"], ph["todo"] = text, True
        store.save(p)
    engine.add(pid, only=phid, chat=chat)
    return {}


def new_text(p: dict, ph: dict, text: str) -> str:
    """Текст проекта, где одна фраза заменена. Строки и пустые строки остаются на местах."""
    at, span = 0, None
    for x in p["phrases"]:
        m = re.compile(r"\s+".join(map(re.escape, x["text"].split()))).search(p["text"], at)
        if not m:
            break
        at = m.end()
        if x is ph:
            span = m.span()
    if span:
        a, b = p["text"][:span[0]], p["text"][span[1]:]
        if not text:
            b = b.lstrip(" \t")
            if not a or a.endswith("\n"):  # фраза занимала всю строку: убираем и строку
                b = b.removeprefix("\n")
        out = re.sub(r"[ \t]+(?=\n)", "", re.sub(r"\n{3,}", "\n\n", a + text + b)).strip()
        want = [[text if x is ph else x["text"], x["para"]] for x in p["phrases"]]
        if not text:
            i = p["phrases"].index(ph)
            if i:
                want[i - 1][1] = want[i - 1][1] or ph["para"]
            want.pop(i)
            want[-1][1] = False
        if [[x["text"], x["para"]] for x in textkit.split(out)] == want:
            return out
    rest = [(text if x is ph else x["text"], x["para"]) for x in p["phrases"] if text or x is not ph]
    return "".join(t + ("\n\n" if para else "\n") for t, para in rest).strip()


@app.post("/api/project/{pid}/phrase/{phid}/version")
def version(pid: str, phid: str, m: dict):
    with store.lock:
        free(pid)
        p = store.project(pid)
        ph = phrase(p, phid)
        v = next((v for v in ph["versions"] if v["n"] == m.get("n")), None)
        if not v or not store.path_of(p, v["file"]).exists():
            raise Oops("Этой версии уже нет", "", 404)
        ph["cur"], ph["todo"] = v["n"], False
        if v.get("text") and v["text"] != ph["text"]:
            p["text"] = new_text(p, ph, v["text"])
            ph["text"] = v["text"]
        store.layout(p)
        store.assemble(p)
        store.save(p)
        return full_view(p)


@app.delete("/api/project/{pid}/phrase/{phid}")
def drop_phrase(pid: str, phid: str):
    with store.lock:
        free(pid)
        p = store.project(pid)
        ph = phrase(p, phid)
        if len(p["phrases"]) == 1:
            raise Oops("Это единственная фраза", "Удалите проект целиком.")
        p["text"] = new_text(p, ph, "")
        i = p["phrases"].index(ph)
        if ph["para"] and i:
            p["phrases"][i - 1]["para"] = True
        p["phrases"].pop(i)
        p["dropped"] = p.get("dropped", []) + ph["versions"]
        store.layout(p)
        store.assemble(p)
        store.save(p)
        return full_view(p)


def sound(pid: str, what: str, n: int) -> Path:
    p = store.project(pid)
    if what == "full":
        f = store.path_of(p, store.FULL)
    elif what == "dropped":
        d = p.get("dropped", [])
        f = store.path_of(p, d[n]["file"]) if 0 <= n < len(d) else Path("-")
    else:
        ph = phrase(p, what)
        v = next((v for v in ph["versions"] if v["n"] == (n or ph["cur"])), None)
        f = store.path_of(p, v["file"]) if v else Path("-")
    if not f.exists():
        raise Oops("Файла нет в папке ролика", "Его удалили или перенесли. Переозвучьте фразу.", 404)
    return f


def wav(path: Path) -> Response:
    return Response(path.read_bytes(), media_type="audio/wav")  # целиком в память: файл не остаётся занятым


@app.get("/api/audio/{pid}/{what}/{n}")
def audio(pid: str, what: str, n: int):
    return wav(sound(pid, what, n))


@app.get("/api/peaks/{pid}/{what}/{n}")
def peaks(pid: str, what: str, n: int, bars: int = 150):
    return {"peaks": audiokit.peaks(sound(pid, what, n), min(400, max(10, bars)))}


# ── голоса ───────────────────────────────────────────────────────────────────
@app.post("/api/voice-draft")
async def voice_draft(request: Request):
    body = await request.body()
    return await run_in_threadpool(take_draft, body)


def take_draft(body: bytes) -> dict:
    for k in list(drafts)[:-3]:
        Path(drafts.pop(k)["file"]).unlink(missing_ok=True)
    did = uuid.uuid4().hex[:12]
    f = engine.tmp / f"voice-{did}.wav"
    f.write_bytes(body)
    try:
        a = audiokit.read(f)
    except audiokit.BadAudio:
        f.unlink(missing_ok=True)
        raise
    whole = len(a) / audiokit.SR
    if whole < 0.5:
        f.unlink(missing_ok=True)
        raise Oops("Запись пустая", "Запишите голос ещё раз или выберите другой файл.")
    a = audiokit.best_part(a)
    quality = audiokit.judge(a)
    audiokit.write(f, audiokit.tidy(a))
    d = drafts[did] = {"id": did, "file": str(f), "whole": round(whole, 1), "quality": quality, "peaks": audiokit.peaks(f, 90),
                       "text": "", "text_ready": False, "alike": None, "ready": False}
    if d["quality"]["length"][1] != "red":
        threading.Thread(target=voice_check, args=(engine, d), daemon=True).start()
    else:
        d["text_ready"] = d["ready"] = True
    return draft_view(d)


ONE_VOICE = 0.4


def draft_view(d: dict) -> dict:
    many = None if d["alike"] is None else ("Один", "green") if d["alike"] >= ONE_VOICE else ("Похоже, не один", "yellow")
    return {**{k: v for k, v in d.items() if k != "file"}, "speakers": many}


def draft(did: str) -> dict:
    if did not in drafts:
        raise Oops("Запись не сохранилась", "Запишите голос ещё раз или выберите файл.", 404)
    return drafts[did]


@app.get("/api/voice-draft/{did}")
def get_draft(did: str):
    return draft_view(draft(did))


@app.get("/api/voice-draft/{did}/audio")
def draft_audio(did: str):
    return wav(Path(draft(did)["file"]))


@app.post("/api/voices")
def add_voice(m: dict):
    d = draft(str(m.get("draft", "")))
    if not m.get("allowed"):
        raise Oops("Нужно разрешение на голос", "Отметьте, что это ваш голос или вам разрешили его копировать.")
    q = d["quality"]
    for k, what in (("length", "Запишите хотя бы десять секунд речи."), ("volume", "Запишите ещё раз ближе к микрофону или тише."), ("noise", "Запишите ещё раз в тихом месте.")):
        if q[k][1] == "red":
            raise Oops({"length": "Запись слишком короткая", "volume": "С громкостью записи беда", "noise": "В записи много шума"}[k], what)
    v = store.add_voice(Path(d["file"]), str(m.get("name", "")), str(m.get("text", "")), q)
    Path(drafts.pop(d["id"])["file"]).unlink(missing_ok=True)
    return {"id": v["id"]}


@app.post("/api/voice/{vid}")
def change_voice(vid: str, m: dict):
    return store.change_voice(vid, **{k: str(m[k]) for k in ("name", "text") if k in m})


@app.delete("/api/voice/{vid}")
def drop_voice(vid: str):
    if any(store.project(j["project"])["voice"] == vid for j in engine.jobs):
        raise Oops("Этим голосом сейчас идёт озвучка", "Дождитесь конца или остановите её.", 409)
    store.drop_voice(vid)
    return {}


@app.get("/api/voice/{vid}/audio")
def voice_audio(vid: str):
    store.voice(vid)
    return wav(store.voice_file(vid))


# ── папки и место ────────────────────────────────────────────────────────────
picking = threading.Lock()


@app.post("/api/pick-folder")
def pick_folder(m: dict):
    if not picking.acquire(blocking=False):
        raise Oops("Окно выбора папки уже открыто", "Найдите его за этим окном.", 409)
    try:
        return {"folder": platform_tools.pick_folder(str(m.get("start", "")) or str(store.projects_dir()))}
    finally:
        picking.release()


@app.post("/api/open-folder")
def open_folder(m: dict):
    f = Path(store.project(m["project"])["folder"]) if m.get("project") else config.ROOT
    if not f.exists():
        raise Oops("Папки нет", "Её перенесли или удалили, или диск не подключён.", 404)
    platform_tools.open_folder(f)
    return {}


_heavy = {"busy": False}


def tree_size(*roots) -> int:
    total, stack = 0, [str(r) for r in roots if r and Path(r).exists()]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        total += e.stat(follow_symlinks=False).st_size
        except OSError:
            pass
    return total


def heavy() -> dict:
    """Программу и модели обходим раз в неделю и в фоне: файлов много, диск может быть медленным."""
    f = store.DATA / "sizes.json"
    s = store.load_json(f, {})
    fast = sorted(str(p) for p in razgon.FAST.glob("*/*.json"))  # быстрая копия появилась или сменилась — считаем заново
    if (time.time() - s.get("at", 0) > 7 * 86400 or s.get("fast") != fast) and not _heavy["busy"]:
        _heavy["busy"] = True

        def go():
            try:
                c = config.load()
                envs = {str(Path(c[k]).parent.parent) for k in ("tts_python", "stt_python")}
                hub = Path(c["hf_home"]) / "hub"
                m = tree_size(hub / f"models--{c['model'].replace('/', '--')}") if "/" in c["model"] and not Path(c["model"]).exists() else tree_size(c["model"])
                w = tree_size(c["stt_model"]) if Path(c["stt_model"]).exists() else tree_size(hub / f"models--Systran--faster-whisper-{c['stt_model']}")
                store.save_json(f, {"at": time.time(), "fast": fast, "program": tree_size(*envs) + tree_size(config.ROOT / "app", WEB, razgon.FAST), "model": m, "stt": w})
            finally:
                _heavy["busy"] = False
        threading.Thread(target=go, daemon=True).start()
    return s


def storage_total() -> int:
    s = heavy()
    return sum(s.get(k, 0) for k in ("program", "model", "stt")) + sum(store.sizes(p)["all"] for p in store.projects()) + voices_size()


def voices_size() -> int:
    return sum(store.size(store.voice_file(v["id"])) for v in store.voices())


@app.get("/api/storage")
def storage():
    s = heavy()
    rows = [{"id": p["id"], "name": p["name"], **store.sizes(p)} for p in store.projects()]
    rows.sort(key=lambda x: -x["all"])
    return {"program": s.get("program"), "model": s.get("model"), "stt": s.get("stt"), "voices": voices_size(), "projects": rows,
            "free": shutil.disk_usage(config.ROOT).free, "disk": config.ROOT.drive.rstrip(":"), "total": storage_total()}


@app.post("/api/clean-versions")
def clean_versions(m: dict):
    freed, busy = 0, []
    for p in [store.project(m["project"])] if m.get("project") else store.projects():
        with store.lock:
            if engine.job_of(p["id"]):
                continue
            p = store.project(p["id"])
            was = store.sizes(p)["old"]
            busy += store.drop_old(p)
            freed += was - store.sizes(p)["old"]
    if busy:
        raise Oops("Часть файлов занята другой программой", "Закройте их в плеере или монтажке и удалите ещё раз.", 409)
    return {"freed": freed}


# ── чаты ─────────────────────────────────────────────────────────────────────
@app.get("/api/chats")
def chats():
    rows: dict[tuple, dict] = {}
    names = {p["id"]: p["name"] for p in store.projects()}
    for x in store.settings()["chat_log"]:
        r = rows.setdefault((x["chat"], x["project"]), {"chat": x["chat"], "project": x["project"], "count": 0})
        r.update(name=names.get(x["project"], x["name"]), at=x["at"], alive=x["project"] in names)
        r["count"] += 1
    return {"text": chattext.for_chat(), "rows": sorted(rows.values(), key=lambda r: -r["at"])}


@app.get("/{path:path}")
def web(path: str):
    if "\0" in path:
        raise Oops("Такой страницы нет", "", 404)
    f = (WEB / (path or "index.html")).resolve()
    if path.startswith("api/") or not f.is_relative_to(WEB) or not f.is_file():
        raise Oops("Такой страницы нет", "", 404)
    types = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".html": "text/html", ".ico": "image/x-icon", ".png": "image/png"}
    return FileResponse(f, media_type=types.get(f.suffix))


# ── запуск ───────────────────────────────────────────────────────────────────
def only_one():
    """Замок на папку данных. Держится, пока жив процесс, даже если его убили."""
    f = open(store.DATA / "lock", "a+b")
    try:
        if sys.platform == "win32":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def main():
    global engine, port
    store.DATA.mkdir(parents=True, exist_ok=True)
    (store.DATA / "logs").mkdir(exist_ok=True)
    h = logging.handlers.RotatingFileHandler(store.DATA / "logs" / "server.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])
    if sys.stdout is None or sys.stderr is None:  # pythonw: печатать некуда
        sys.stdout = sys.stderr = open(os.devnull, "w")
    lock = only_one()
    if not lock:
        return  # программа уже запущена, второй экземпляр затёр бы её данные
    first = int(os.environ.get("MOY_GOLOS_PORT", config.PORT))
    s = None
    for port in range(first, first + 20):
        s = socket.socket()
        if sys.platform == "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(("127.0.0.1", port))
            break
        except OSError:
            s.close()
    else:
        raise SystemExit("нет свободного порта")
    store.settle()
    store.recover()
    engine = Engine()
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))

    def quiet():
        global last_call
        seen = time.time()
        while not server.should_exit:
            time.sleep(5)
            if time.time() - seen > 60:  # компьютер спал: даём окну время отозваться
                last_call = time.time()
            seen = time.time()
            if engine.jobs or engine.warming:
                continue
            if time.time() - last_call > float(os.environ.get("MOY_GOLOS_QUIET", QUIET)):
                server.should_exit = True
    threading.Thread(target=quiet, daemon=True).start()
    (store.DATA / "port").write_text(str(port))
    log.info("порт %s", port)
    try:
        server.run(sockets=[s])
    finally:
        engine.close()
        (store.DATA / "port").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
