"""Быстрый старт, когда программа стоит на обычном жёстком диске.
Библиотеки Python — это десятки тысяч мелких файлов, и такой диск собирает их минутами. Поэтому после первой удачной
озвучки кладём копию мелких файлов на системный диск, а у крупных библиотек, которые остаются на месте, запоминаем
нужные куски и читаем их подряд. Это только ускорение: любая ошибка пишется в журнал и ничего не останавливает."""
import ctypes
import hashlib
import json
import os
import shutil
import struct
import sys
import threading
import time
from pathlib import Path

import config

WIN = sys.platform == "win32"
SITE = Path(sys.prefix) / "Lib" / "site-packages"
OFF = not WIN or os.environ.get("MOY_GOLOS_FAST") == "0"
FAST = Path(os.environ.get("MOY_GOLOS_FAST") or Path(os.environ.get("LOCALAPPDATA", ".")) / "moy-golos")
BIG = {"torch": ("lib", "include")}  # крупное и ненужное при запуске не копируем
GAP = 64  # страниц: разрывы короче 256 КБ дешевле прочитать, чем перескочить
_t0 = time.time()
_took = 0.0  # сколько грузились
_done = False


def _home() -> Path:
    """Своя копия на каждый набор библиотек: обновили или перенесли — будет новая."""
    key = f"{sys.prefix}|{sys.version}|{SITE.stat().st_mtime_ns}"
    return FAST / hashlib.sha1(key.encode()).hexdigest()[:12]


def _say(*a):
    print("разгон", *a, file=sys.stderr, flush=True)


# ── перед загрузкой ──────────────────────────────────────────────────────────
def ahead(name: str) -> None:
    global _t0
    _t0 = time.time()
    if OFF:
        return
    try:
        home = _home()
        if not (home / f"{name}.json").exists():  # пишется последним: значит, копия для этой части программы полная
            return
        m = json.loads((home / f"{name}.json").read_text(encoding="utf-8"))
        at = next((i for i, p in enumerate(sys.path) if p.lower().rstrip("\\") == str(SITE).lower()), len(sys.path))
        for p, parts in m["pages"].items():
            _pull(p, parts)
        if m["torch"]:
            _torch(SITE / "torch" / "lib")
        sys.path.insert(at, str(home / "site"))
        _say("копия на быстром диске", round(time.time() - _t0, 1))
    except Exception as e:  # noqa: BLE001
        _say("не сработал", repr(e))


def _torch(lib: Path) -> None:
    """torch ищет свои библиотеки рядом с собой, а они остались на прежнем месте: загружаем их так же, как он сам."""
    os.add_dll_directory(str(lib))
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.LoadLibraryExW.restype = ctypes.c_void_p
    k.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_ulong]
    for f in sorted(lib.glob("*.dll")):
        if not k.LoadLibraryExW(str(f), None, 0x1100):
            _say("не загрузилась", f.name, ctypes.get_last_error())


# ── после удачной работы ─────────────────────────────────────────────────────
def loaded() -> None:
    global _took
    _took = time.time() - _t0


def remember(name: str) -> None:
    """Зовут после каждого дела, работает один раз за запуск и только на медленном диске."""
    global _done
    if not OFF and not _done:
        _done = True
        threading.Thread(target=_remember, args=(name,), daemon=True).start()


def _remember(name: str) -> None:
    try:
        home = _home()
        f = home / f"{name}.json"
        if f.exists() or not _slow():
            return
        t = time.time()
        (home / "site").mkdir(parents=True, exist_ok=True)
        (home / "env.txt").write_text(sys.prefix, encoding="utf-8")
        torch = "torch" in sys.modules
        m = {"torch": torch, "pages": _used_pages() if torch else {}}
        n = _copy(home / "site")
        tmp = home / f"{name}.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)
        _clean(home)
        _say("копия готова, библиотек", n, "за", round(time.time() - t), "с")
    except Exception as e:  # noqa: BLE001
        _say("копия не сделана", repr(e))


def _slow() -> bool:
    if os.environ.get("MOY_GOLOS_FAST"):
        return True
    env, fast = (os.path.splitdrive(p)[0].upper() for p in (str(SITE), str(FAST)))
    if env == fast or _seek(fast) or shutil.disk_usage(fast + "\\").free < 10e9:
        return False
    s, mark = _seek(env), FAST / f"{env[0]}.slow"
    if s is None and _took > 90:  # внешний диск о себе не сообщает, судим по времени запуска
        FAST.mkdir(parents=True, exist_ok=True)
        mark.touch()
    return mark.exists() if s is None else s


def _seek(drive: str) -> bool | None:
    """Есть ли у диска головка, которая тратит время на переезды. None — диск не ответил."""
    k = _kernel()
    h = k.CreateFileW(f"\\\\.\\{drive}", 0, 3, None, 3, 0, None)
    if h in (None, ctypes.c_void_p(-1).value):
        return None
    q, out, n = struct.pack("III", 7, 0, 0), ctypes.create_string_buffer(12), ctypes.c_ulong()  # StorageDeviceSeekPenaltyProperty
    ok = k.DeviceIoControl(ctypes.c_void_p(h), 0x2D1400, q, 12, out, 12, ctypes.byref(n), None)
    k.CloseHandle(ctypes.c_void_p(h))
    return bool(out.raw[8]) if ok and n.value >= 9 else None


def _copy(site: Path) -> int:
    """Копируем только то, чем пользовались. Остальное Python по-прежнему найдёт на старом месте."""
    base = str(SITE).lower() + os.sep
    used = {p for m in list(sys.modules.values()) if isinstance(p := getattr(m, "__dict__", {}).get("__file__"), str) and p.lower().startswith(base)}
    tops = {p[len(base):].split(os.sep)[0] for p in used}
    dirs = {os.path.dirname(p).lower() for p in used}
    tops = {t for t in tops if (SITE / t).is_file() or (SITE / t / "__init__.py").is_file()}
    tops |= {p.name for x in ("*.libs", "*.dist-info") for p in SITE.glob(x)}
    done = 0
    for t in sorted(tops, key=lambda t: not t.endswith((".libs", ".dist-info"))):  # сначала то, без чего библиотека не заработает
        if (site / t).exists():
            continue
        src, tmp = SITE / t, site.parent / f"tmp-{os.getpid()}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()

        def skip(d, names, t=t, src=src):
            top = BIG.get(t, ()) if Path(d) == src else ()
            return [x for x in names if x in top or x == "tests" and not any(y.startswith(os.path.join(d, x).lower()) for y in dirs)]
        if src.is_dir():
            shutil.copytree(src, tmp / t, ignore=skip)
        else:
            shutil.copy2(src, tmp / t)
        try:
            os.rename(tmp / t, site / t)  # появляется целиком или никак
            done += 1
        except OSError:
            pass  # второй процесс успел раньше
        shutil.rmtree(tmp, ignore_errors=True)
    return done


def _clean(home: Path) -> None:
    """Убираем копии от прежних версий этих же библиотек и от удалённой программы."""
    for d in home.glob("tmp-*"):
        if time.time() - d.stat().st_mtime > 3600:
            shutil.rmtree(d, ignore_errors=True)
    for d in FAST.iterdir():
        try:
            env = (d / "env.txt").read_text(encoding="utf-8")
        except OSError:
            continue
        gone = not os.path.exists(env) and os.path.exists(os.path.splitdrive(env)[0] + "\\")
        if d != home and (gone or env == sys.prefix):
            shutil.rmtree(d, ignore_errors=True)


# ── Windows ──────────────────────────────────────────────────────────────────
def _kernel():
    k, p, u = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.c_void_p, ctypes.c_ulong
    for f in ("CreateFileW", "CreateFileMappingW", "MapViewOfFile", "GetCurrentProcess"):
        getattr(k, f).restype = p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, u, u, p, u, u, p]
    k.CreateFileMappingW.argtypes = [p, p, u, u, u, ctypes.c_wchar_p]
    k.MapViewOfFile.argtypes = [p, u, u, u, ctypes.c_size_t]
    k.PrefetchVirtualMemory.argtypes = [p, ctypes.c_size_t, p, u]
    return k


def _used_pages() -> dict:
    """Какие куски каких библиотек с медленного диска сейчас в памяти: {путь: [[начало, длина], …]} в страницах."""
    import numpy as np
    k, ps = _kernel(), ctypes.WinDLL("psapi")
    me = ctypes.c_void_p(k.GetCurrentProcess())
    mods, need = (ctypes.c_void_p * 4096)(), ctypes.c_ulong()
    ps.EnumProcessModulesEx(me, mods, ctypes.sizeof(mods), ctypes.byref(need), 3)
    keep, out = tuple(str(SITE / t / x).lower() + os.sep for t, xs in BIG.items() for x in xs), {}
    for m in mods[:min(need.value // 8, 4096)]:
        name, info = ctypes.create_unicode_buffer(1000), (ctypes.c_size_t * 3)()
        ps.GetModuleFileNameExW(me, ctypes.c_void_p(m), name, 1000)
        ps.GetModuleInformation(me, ctypes.c_void_p(m), info, ctypes.sizeof(info))
        n = (info[1] & 0xFFFFFFFF) // 4096
        if not name.value.lower().startswith(keep) or not n:
            continue
        a = np.zeros((n, 2), np.uint64)
        a[:, 0] = info[0] + np.arange(n, dtype=np.uint64) * 4096
        if ps.QueryWorkingSetEx(me, a.ctypes.data_as(ctypes.c_void_p), a.nbytes):
            on = np.flatnonzero(a[:, 1] & 1)
            if len(on):
                out[name.value] = [[int(p[0]), int(p[-1] - p[0]) + 1] for p in np.split(on, np.flatnonzero(np.diff(on) > GAP) + 1)]
    return out


def _pull(path: str, parts: list) -> None:
    k = _kernel()
    h = k.CreateFileW(path, 0x80000000 | 0x20000000, 5, None, 3, 0, None)  # чтение и исполнение
    if h in (None, ctypes.c_void_p(-1).value):
        return
    m = k.CreateFileMappingW(h, None, 0x02 | 0x1000000, 0, 0, None)  # PAGE_READONLY | SEC_IMAGE: те же страницы возьмёт загрузчик
    k.CloseHandle(ctypes.c_void_p(h))
    if not m:
        return
    base = k.MapViewOfFile(m, 4, 0, 0, 0)
    k.CloseHandle(ctypes.c_void_p(m))
    if base:
        r = (ctypes.c_size_t * (2 * len(parts)))(*[x for a, n in parts for x in (base + a * 4096, n * 4096)])
        k.PrefetchVirtualMemory(k.GetCurrentProcess(), len(parts), r, 0)
        k.UnmapViewOfFile(ctypes.c_void_p(base))  # прочитанное остаётся в кеше, а вторая копия библиотек заняла бы 3 ГБ
