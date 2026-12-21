"""Проекты, голоса и настройки. Всё лежит обычными файлами: описание в dannye/, звук в папке ролика."""
import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

import audiokit

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("MOY_GOLOS_DATA") or ROOT / "dannye")
FULL, PHRASES, OLD, TEXT = "ozvuchka.wav", "Фразы", "Прошлые версии", "tekst.txt"
lock = threading.RLock()


class Oops(Exception):
    """Ошибка, которую человек увидит как есть: что случилось и что сделать."""

    def __init__(self, title, what="", code=400):
        super().__init__(title)
        self.title, self.what, self.code = title, what, code


def now() -> int:
    return int(time.time())


_mem: dict[Path, str] = {}  # описания держим в памяти: диск может быть медленным
_seen: set[Path] = set()
rev = 0  # растёт при каждом изменении, по нему окно понимает, что пора обновиться


def swap(tmp: Path, path: Path):
    for k in range(6):  # антивирус или плеер могут на мгновение держать файл
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if k == 5:
                raise
            time.sleep(0.05 * (k + 1))


def save_json(path: Path, value, quiet=False):
    """quiet — мелочь вроде черновика: окно о ней знает, а ждать медленный диск не стоит."""
    global rev
    text = json.dumps(value, ensure_ascii=False, indent=1)
    with lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            if not quiet:
                os.fsync(f.fileno())  # иначе при отключении света описание может остаться пустым
        swap(tmp, path)
        _mem[path] = text
        rev += not quiet


def load_json(path: Path, default):
    """Прочитанное один раз отдаём из памяти без замка: окно не ждёт, пока медленный диск допишет файл."""
    text = _mem.get(path)
    if text is not None:
        return json.loads(text)
    with lock:
        return _load(path, default)


def _load(path: Path, default):
    try:
        text = path.read_text(encoding="utf-8")
        value = json.loads(text)
    except FileNotFoundError:
        return default
    except ValueError:  # файл испорчен: не затираем, откладываем в сторону
        path.replace(path.with_name(f"{path.name}.broken-{now()}"))
        return default
    _mem[path] = text
    return value


def load_all(folder: Path) -> list[dict]:
    if folder not in _seen:
        for p in folder.glob("*.json"):
            load_json(p, None)
        _seen.add(folder)
    return [json.loads(t) for p, t in list(_mem.items()) if p.parent == folder]


def drop_json(path: Path):
    global rev
    path.unlink(missing_ok=True)
    _mem.pop(path, None)
    rev += 1


# ── настройки ────────────────────────────────────────────────────────────────
DEFAULTS = {"theme": "dark", "gap": 0.3, "para": 0.8, "check": True, "chats": True, "main_voice": "", "projects_dir": "", "chat_log": [], "root": "", "rate": 0.0, "load": 0,
            "draft": {"text": "", "project": "", "voice": ""}}


def settings() -> dict:
    return {**DEFAULTS, **load_json(DATA / "settings.json", {})}


def set_settings(quiet=False, **kw) -> dict:
    with lock:
        s = {**settings(), **{k: v for k, v in kw.items() if k in DEFAULTS}}
        save_json(DATA / "settings.json", s, quiet)
        return s


def projects_dir() -> Path:
    own = DATA if os.environ.get("MOY_GOLOS_DATA") else ROOT  # у тестов своя папка
    return Path(settings()["projects_dir"] or own / "Проекты")


# ── голоса ───────────────────────────────────────────────────────────────────
def voices() -> list[dict]:
    return sorted(load_all(DATA / "voices"), key=lambda v: v["created"])


def voice(vid: str) -> dict:
    v = next((v for v in voices() if v["id"] == vid), None)
    if not v:
        raise Oops("Такого голоса нет", "Выберите другой голос в настройках.", 404)
    return v


def voice_file(vid: str) -> Path:
    return DATA / "voices" / f"{vid}.wav"


def add_voice(wav: Path, name: str, text: str, quality: dict) -> dict:
    with lock:
        name = free_name(name.strip() or "Мой голос", [v["name"] for v in voices()])
        vid = uuid.uuid4().hex[:8]
        voice_file(vid).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(wav, voice_file(vid))
        v = {"id": vid, "name": name, "text": text.strip(), "seconds": round(audiokit.seconds(voice_file(vid)), 1),
             "quality": quality, "created": time.time(), "used": 0}
        save_json(DATA / "voices" / f"{vid}.json", v)
        if not settings()["main_voice"]:
            set_settings(main_voice=vid)
        return v


def change_voice(vid: str, **kw) -> dict:
    with lock:
        v = voice(vid)
        if "name" in kw:
            kw["name"] = free_name(kw["name"].strip() or v["name"], [x["name"] for x in voices() if x["id"] != vid])
        v.update({k: kw[k] for k in ("name", "text", "used") if k in kw})
        save_json(DATA / "voices" / f"{vid}.json", v)
        return v


def drop_voice(vid: str):
    with lock:
        voice(vid)
        drop_json(DATA / "voices" / f"{vid}.json")
        voice_file(vid).unlink(missing_ok=True)
        if settings()["main_voice"] == vid:
            rest = voices()
            set_settings(main_voice=rest[0]["id"] if rest else "")


def free_name(name: str, taken: list[str]) -> str:
    low, out, n = {t.lower() for t in taken}, name, 2
    while out.lower() in low:
        out, n = f"{name} {n}", n + 1
    return out


# ── проекты ──────────────────────────────────────────────────────────────────
def folder_name(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name)
    s = re.sub(r"\s+", " ", s).strip(" .")[:80].strip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", s):
        s += "_"
    return s or "Проект"


def _pfile(pid: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{8}", pid or ""):
        raise Oops("Такого проекта нет", "", 404)
    return DATA / "projects" / f"{pid}.json"


def projects() -> list[dict]:
    return sorted(load_all(DATA / "projects"), key=lambda p: -p["updated"])


def project(pid: str) -> dict:
    p = load_json(_pfile(pid), None)
    if not p:
        raise Oops("Такого проекта нет", "", 404)
    return p


def save(p: dict, touch=True) -> dict:
    if touch:
        p["updated"] = time.time()
    p["rev"] = p.get("rev", 0) + 1
    save_json(_pfile(p["id"]), p)
    return p


def check_folder(folder: str) -> Path:
    f = Path(os.path.expandvars(os.path.expanduser(folder.strip().strip('"'))))
    if not f.is_absolute():
        raise Oops("Укажите папку полностью", "Например, E:\\Ролики\\Мой ролик." if os.name == "nt" else "Например, /Users/имя/Movies/Мой ролик.")
    if f.parent == f:
        raise Oops("Выберите папку, а не весь диск", "Создайте на диске отдельную папку для ролика.")
    try:
        f.mkdir(parents=True, exist_ok=True)
        probe = f / f".moy-golos-{uuid.uuid4().hex[:6]}"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as e:
        raise Oops("В эту папку нельзя сохранить", "Проверьте, что диск подключён, или выберите другую папку.") from e
    return f


def add_project(name: str, folder: str = "") -> dict:
    with lock:
        name = free_name(name.strip()[:120] or "Новый проект", [p["name"] for p in projects()])
        if folder:
            f = check_folder(folder)
        else:
            base, n = projects_dir() / folder_name(name), 2
            f = base
            while f.exists() and any(f.iterdir()):
                f, n = base.with_name(f"{base.name} {n}"), n + 1
            f = check_folder(str(f))
        same = next((p for p in projects() if os.path.normcase(p["folder"]) == os.path.normcase(str(f))), None)
        if same:
            raise Oops("Эта папка уже занята", f"В ней лежит проект «{same['name']}».")
        return save({"id": uuid.uuid4().hex[:8], "name": name, "folder": str(f), "voice": "", "gap": None, "para": None,
                     "text": "", "phrases": [], "full": None, "source": "", "created": time.time()})


def settle():
    """Папку программы перенесли или у диска сменилась буква: проекты, которые лежали внутри неё, ищем на новом месте."""
    with lock:
        was = settings()["root"]
        if was == str(ROOT):
            return
        for p in projects() if was else []:
            try:
                f = ROOT / Path(p["folder"]).relative_to(was)
            except ValueError:
                continue  # папка ролика лежит отдельно, её никто не двигал
            if f.is_dir():
                p["folder"] = str(f)
                save(p, touch=False)
        set_settings(root=str(ROOT))


def project_by(name: str = "", folder: str = "") -> dict | None:
    for p in projects():
        if folder and os.path.normcase(os.path.normpath(p["folder"])) == os.path.normcase(os.path.normpath(folder)):
            return p
    if name and not folder:
        return next((p for p in projects() if p["name"].lower() == name.strip().lower()), None)
    return None


def path_of(p: dict, rel: str) -> Path:
    return Path(p["folder"]) / rel


def current(ph: dict) -> dict | None:
    return next((v for v in ph["versions"] if v["n"] == ph["cur"]), None)


def has_sound(p: dict, ph: dict) -> bool:
    v = current(ph)
    return bool(v) and path_of(p, v["file"]).exists()


def set_text(p: dict, parts: list[dict], voice_id: str):
    """Новый текст: одинаковые фразы тем же голосом остаются как есть, у изменившихся прежний звук уходит в версии."""
    from difflib import SequenceMatcher
    old, out = p["phrases"], []
    ops = SequenceMatcher(None, [x["text"] for x in old], [x["text"] for x in parts], autojunk=False).get_opcodes()
    lost = []
    for op, a, b, c, d in ops:
        for k in range(max(b - a, d - c)):
            o = old[a + k] if a + k < b else None
            n = parts[c + k] if c + k < d else None
            if n is None:
                lost.append(o)
                continue
            ph = o or {"id": uuid.uuid4().hex[:8], "versions": [], "cur": 0}
            cur = current(ph)
            fresh = cur and cur["text"] == n["text"] and cur["voice"] == voice_id and path_of(p, cur["file"]).exists()
            out.append({**ph, "text": n["text"], "para": n["para"], "todo": not fresh})
    p["phrases"] = out
    p["dropped"] = p.get("dropped", []) + [v for ph in lost for v in ph["versions"]]


def all_versions(p: dict) -> list[dict]:
    return [v for ph in p["phrases"] for v in ph["versions"]] + p.get("dropped", [])


def place(p: dict, i: int) -> str:
    return f"{PHRASES}/{i + 1:0{max(2, len(str(len(p['phrases']))))}d}.wav"


def layout(p: dict):
    """Раскладывает файлы: стоящие сейчас — «Фразы/01.wav», прежние — «Прошлые версии/01-1.wav». Чужие файлы не трогает.

    План переездов записан в описании до первого переименования: после сбоя раскладка доводится до конца, звук не теряется."""
    if not Path(p["folder"]).is_dir():
        raise Oops("Папка ролика недоступна", "Проверьте, что диск подключён, и повторите.", 409)
    before = load_json(_pfile(p["id"]), p)
    if p.get("moving"):
        _finish(p)
    plan, taken = [], set()

    def want(v, rel):
        if not path_of(p, v["file"]).is_file():  # файл удалили руками: его имя может понадобиться другой фразе
            v["file"] = f"-/{uuid.uuid4().hex}"
            return
        base, n = rel, 2
        while rel.lower() in taken:
            rel, n = f"{base[:-4]}-{n}.wav", n + 1
        taken.add(rel.lower())
        if v["file"] != rel:
            plan.append([v["file"], f"{PHRASES}/{uuid.uuid4().hex}.part", rel])

    for i, ph in enumerate(p["phrases"], 1):
        for v in ph["versions"]:
            want(v, place(p, i - 1) if v["n"] == ph["cur"] else f"{OLD}/{Path(place(p, i - 1)).stem}-{v['n']}.wav")
    for k, v in enumerate(p.get("dropped", []), 1):
        want(v, f"{OLD}/убрано-{k}.wav")
    if not plan:
        return
    p["moving"] = {"aside": False, "list": plan}  # сначала всё в сторону, иначе 01 и 02 при обмене затрут друг друга
    save(p, touch=False)
    try:
        _finish(p)
    except (Oops, OSError):
        if not p["moving"]["aside"]:  # файл занят: возвращаем всё как было
            for src, tmp, _ in plan:
                if path_of(p, tmp).exists():
                    _move(path_of(p, tmp), path_of(p, src))
            save(before, touch=False)
        raise


def _finish(p: dict):
    m = p["moving"]
    if not m["aside"]:
        for src, tmp, _ in m["list"]:
            if path_of(p, src).exists() and not path_of(p, tmp).exists():
                path_of(p, tmp).parent.mkdir(parents=True, exist_ok=True)
                _move(path_of(p, src), path_of(p, tmp))
        names = {src: tmp for src, tmp, _ in m["list"]}
        for v in all_versions(p):
            v["file"] = names.get(v["file"], v["file"])
        m["aside"] = True
        save(p, touch=False)
    for _, tmp, rel in m["list"]:
        src, dst = path_of(p, tmp), path_of(p, rel)
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                keep_foreign(dst)
            _move(src, dst)
    names = {tmp: rel for _, tmp, rel in m["list"]}
    for v in all_versions(p):
        v["file"] = names.get(v["file"], v["file"])
    del p["moving"]
    save(p, touch=False)


def recover():
    """После обрыва питания доводим начатые переезды."""
    for p in projects():
        if p.get("moving"):
            try:
                _finish(p)
            except (Oops, OSError):
                pass  # диск не подключён: довершит следующая раскладка


def _move(a: Path, b: Path):
    for k in range(8):  # файл может быть открыт в плеере или монтажке
        try:
            os.replace(a, b)
            return
        except PermissionError as e:
            if k == 7:
                raise Oops("Файл занят другой программой", f"Закройте «{a.name}» в плеере или монтажке и повторите.", 409) from e
            time.sleep(0.1 * (k + 1))


def keep_foreign(path: Path):
    """В папке уже лежал чужой файл с таким именем: переименовываем, а не затираем."""
    n = 1
    while (to := path.with_name(f"{path.stem} (прежний{'' if n == 1 else ' ' + str(n)}){path.suffix}")).exists():
        n += 1
    _move(path, to)


def made_of(p: dict) -> list:
    """Из чего собран общий файл. Не совпало с тем, что записано при сборке, — файл устарел."""
    return [[[ph["id"], ph["cur"], ph["para"]] for ph in p["phrases"]], p["gap"], p["para"]]


def voiced(p: dict) -> bool:
    return bool(p["phrases"]) and not any(ph.get("todo") for ph in p["phrases"])


def done(p: dict) -> bool:
    return voiced(p) and bool(p.get("full")) and p["full"].get("of") == made_of(p)


def assemble(p: dict) -> bool:
    """Общий файл из стоящих сейчас фраз. False — озвучены ещё не все."""
    s = settings()
    for k in ("gap", "para"):
        if p[k] is None:
            p[k] = s[k]
    parts = []
    for ph in p["phrases"]:
        v = current(ph)
        if not v or ph.get("todo") or not path_of(p, v["file"]).exists():
            return False
        parts.append((audiokit.read(path_of(p, v["file"])), p["para"] if ph["para"] else p["gap"]))
    if not parts:
        return False
    full = path_of(p, FULL)
    if full.exists() and not p.get("full"):
        keep_foreign(full)
    a = audiokit.join(parts)
    try:
        audiokit.write(full, a)
    except PermissionError as e:
        raise Oops("Файл занят другой программой", f"Закройте {FULL} в плеере или монтажке и повторите.", 409) from e
    p["full"] = {"seconds": round(len(a) / audiokit.SR, 2), "at": now(), "of": made_of(p)}
    note = path_of(p, TEXT)
    if note.exists() and not p.get("note"):
        keep_foreign(note)
    note.write_text(p["text"], encoding="utf-8")
    p["note"] = True
    return True


def files_of(p: dict) -> list[Path]:
    out = [path_of(p, v["file"]) for ph in p["phrases"] for v in ph["versions"]] + [path_of(p, v["file"]) for v in p.get("dropped", [])]
    return out + ([path_of(p, FULL)] if p.get("full") else []) + ([path_of(p, TEXT)] if p.get("note") else [])


def size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def sizes(p: dict) -> dict:
    cur = [current(ph) for ph in p["phrases"]]
    phrases = sum(size(path_of(p, v["file"])) for v in cur if v)
    old = sum(size(path_of(p, v["file"])) for ph in p["phrases"] for v in ph["versions"] if v["n"] != ph["cur"])
    old += sum(size(path_of(p, v["file"])) for v in p.get("dropped", []))
    full = size(path_of(p, FULL)) if p.get("full") else 0
    note = size(path_of(p, TEXT)) if p.get("note") else 0
    return {"full": full, "phrases": phrases, "old": old, "note": note, "all": full + phrases + old + note}


def drop_old(p: dict):
    with lock:
        busy = []

        def drop(v):
            try:
                path_of(p, v["file"]).unlink(missing_ok=True)
                return True
            except PermissionError:
                busy.append(v["file"])
                return False
        for ph in p["phrases"]:
            ph["versions"] = [v for v in ph["versions"] if v["n"] == ph["cur"] or not drop(v)]
        p["dropped"] = [v for v in p.get("dropped", []) if not drop(v)]
        _rm_empty(path_of(p, OLD))
        save(p, touch=False)
        return busy


def _rm_empty(d: Path):
    try:
        d.rmdir()
    except OSError:
        pass  # не пустая или её нет


def drop_project(pid: str):
    """Удаляет только свои файлы. Папка ролика остаётся, если в ней лежит что-то ещё."""
    with lock:
        p = project(pid)
        for f in files_of(p):
            try:
                f.unlink(missing_ok=True)
            except PermissionError as e:
                raise Oops("Файл занят другой программой", f"Закройте «{f.name}» и повторите.", 409) from e
        for d in (path_of(p, PHRASES), path_of(p, OLD), Path(p["folder"])):
            _rm_empty(d)
        drop_json(_pfile(pid))


def move_project(pid: str, folder: str) -> dict:
    with lock:
        p = project(pid)
        to = check_folder(folder)
        old = Path(p["folder"])
        if old.is_dir() and os.path.samefile(to, old):
            return p
        busy = project_by(folder=str(to))
        if busy:
            raise Oops("Эта папка уже занята", f"В ней лежит проект «{busy['name']}».")
        if not old.is_dir():
            ours = [v for ph in p["phrases"] if (v := current(ph))]
            if ours and all(size(to / v["file"]) == v.get("bytes", -1) for v in ours):  # папку переименовали или перенесли сами
                p["folder"] = str(to)
                return save(p)
            if files_of(p):
                raise Oops("Прежняя папка недоступна", "Подключите диск, на котором она лежит, или укажите папку, куда вы перенесли эти файлы.", 409)
        if p.get("moving"):
            _finish(p)
        pairs = []
        for f in files_of(p):
            dst = to / f.relative_to(old)
            if dst.exists():
                keep_foreign(dst)
            if f.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                pairs.append((f, dst))
        for src, dst in pairs:
            shutil.copy2(src, dst)
        p["folder"] = str(to)
        save(p)
        for src, _ in pairs:
            try:
                src.unlink(missing_ok=True)
            except PermissionError:
                pass  # открыт в плеере: копия уже на новом месте
        for d in (old / PHRASES, old / OLD, old):
            _rm_empty(d)
        return p
