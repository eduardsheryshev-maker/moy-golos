"""Очередь озвучки. Один поток делает фразы по порядку: озвучил, послушал, сверил с текстом, при ошибке повторил."""
import json
import logging
import queue
import random
import shutil
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import config
import razgon
import store
import textkit
from store import Oops

log = logging.getLogger("golos")
TRIES = 3
IDLE = 20 * 60  # столько секунд без дела модель остаётся в памяти

WHY = {
    "gpu_memory": ("Не хватает памяти видеокарты", "Закройте программы для записи и монтажа видео и озвучьте ещё раз."),
    "memory": ("Не хватает памяти компьютера", "Закройте лишние программы и вкладки браузера и озвучьте ещё раз."),
    "no_gpu": ("Видеокарта не отвечает", "Нужна видеокарта NVIDIA со свежим драйвером. Если раньше всё работало, перезагрузите компьютер."),
    "no_model": ("Не найдены файлы модели", "Проверьте, что диск с программой подключён, или запустите «Установка» ещё раз."),
    "no_python": ("Программа установлена не до конца", "Запустите «Установка» ещё раз и дождитесь слова «Готово»."),
    "disk_full": ("Кончилось место на диске", "Удалите прошлые версии на странице «Место на диске» или освободите место сами."),
    "dead": ("Озвучка прервалась", "Нажмите «Озвучить» ещё раз. Готовые фразы сохранены."),
    "slow": ("Озвучка зависла", "Нажмите «Озвучить» ещё раз. Готовые фразы сохранены."),
    "fail": ("Не получилось озвучить фразу", "Нажмите «Озвучить» ещё раз. Если повторится, напишите эту фразу по-другому."),
}


def oops(code: str) -> Oops:
    e = Oops(*WHY.get(code, WHY["fail"]), 500)
    e.why = code
    return e


class Worker:
    """Рабочий процесс: спросил строкой, получил строку."""

    def __init__(self, name: str, script: str, python: str):
        self.name, self.script, self.python = name, script, python
        self.proc = None
        self.lock = threading.Lock()
        self.state = "off"  # off, loading, ready
        self.used = time.time()
        self.began = 0.0
        self.n = 0

    def start(self):
        if self.proc and self.proc.poll() is None:
            return
        c = config.load()
        logs = store.DATA / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        self.state = "loading"
        self.began = time.time()
        try:
            with open(logs / f"{self.name}.log", "w", encoding="utf-8") as err:
                self.proc = subprocess.Popen([c[self.python], c[self.script]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=err, env=config.worker_env(c), **config.NO_WINDOW)
        except OSError as e:
            self.state = "off"
            raise oops("no_python") from e
        self.answers = queue.Queue()
        threading.Thread(target=self._listen, args=(self.proc, self.answers), daemon=True).start()

    @staticmethod
    def _listen(proc, answers):
        for line in proc.stdout:
            try:
                answers.put(json.loads(line))
            except ValueError:
                pass
        answers.put(None)

    def ask(self, do: str, wait: float = 180, **kw) -> dict:
        with self.lock:
            self.used = time.time()
            self.start()
            if self.state != "ready" and do != "load":
                self._ask("load", 900, {})
            return self._ask(do, wait, kw)

    def _ask(self, do, wait, kw):
        self.n += 1
        try:
            self.proc.stdin.write((json.dumps({"id": self.n, "do": do, **kw}, ensure_ascii=False) + "\n").encode())
            self.proc.stdin.flush()
        except OSError as e:
            self.stop()
            raise oops("dead") from e
        end = time.time() + wait
        while True:
            try:
                m = self.answers.get(timeout=max(0.1, end - time.time()))
            except queue.Empty:
                self.stop()
                raise oops("slow") from None
            if m is None:
                self.stop()
                raise oops("dead")
            if m["id"] == self.n:
                break
        self.used = time.time()
        if not m["ok"]:
            log.warning("%s %s: %s %s", self.name, do, m["error"], m.get("detail"))
            if do == "load" or m["error"] in ("gpu_memory", "memory", "no_gpu"):
                self.stop()  # после такого процесс начинаем с чистого листа
            raise oops(m["error"])
        if self.state != "ready":
            self.state = "ready"
            if self.name == "tts":  # запоминаем, чтобы в следующий раз сказать, сколько ждать
                store.set_settings(load=round(time.time() - self.began))
        return m

    def stop(self):
        self.state = "off"
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.kill()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                pass


class Engine:
    def __init__(self):
        self.tts = Worker("tts", "tts_script", "tts_python")
        self.stt = Worker("stt", "stt_script", "stt_python")
        self.jobs: list[dict] = []
        self.errors: dict[str, dict] = {}  # проект -> почему встал
        self.no_check = ""  # почему звук не сверяется
        self.warming = False
        self.model_error = None
        self.wake = threading.Condition()
        self.pool = ThreadPoolExecutor(1)
        self.tmp = store.DATA / "tmp"
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.tmp.mkdir(parents=True, exist_ok=True)
        threading.Thread(target=self._loop, daemon=True).start()
        threading.Thread(target=self._idle, daemon=True).start()

    # ── снаружи ──────────────────────────────────────────────────────────────
    def warm(self):
        """Человек начал писать текст: загружаем модель заранее."""
        if self.warming or self.tts.state != "off" or self.jobs:
            return
        self.warming = True

        def go():
            try:
                self.model_error = None
                self.tts.ask("load", 900)
                if store.settings()["check"]:
                    self.stt.ask("load", 900)
            except Oops as e:
                self.model_error = {"title": e.title, "what": e.what}
            finally:
                self.warming = False
        threading.Thread(target=go, daemon=True).start()

    def add(self, pid: str, only: str = "", chat: str = "") -> dict:
        with self.wake:
            busy = self.job_of(pid)
            if busy:
                raise Oops("Этот проект уже озвучивается", "Дождитесь конца или остановите озвучку.", 409)
            job = {"id": uuid.uuid4().hex[:8], "project": pid, "only": only, "chat": chat, "stop": False, "stage": "wait",
                   "phrase": 0, "attempt": 1, "done": 0, "total": 0, "began": 0.0, "chars": 0}
            self.errors.pop(pid, None)
            self.model_error = None
            self.jobs.append(job)
            self.wake.notify_all()
            return job

    def job_of(self, pid: str) -> dict | None:
        return next((j for j in self.jobs if j["project"] == pid), None)

    def stop(self, pid: str):
        with self.wake:
            j = self.job_of(pid)
            if j:
                j["stop"] = True
                if j["stage"] in ("wait", "load"):  # модель догрузится сама и пригодится потом
                    self.jobs.remove(j)

    def view(self, j: dict) -> dict:
        rate = store.settings()["rate"] or 0.35
        left = j["chars"] * rate - (time.time() - j["began"] if j["began"] else 0)
        if self.tts.state != "ready":
            wait = (store.settings()["load"] or 120) - (time.time() - self.tts.began if self.tts.state == "loading" else 0)
            left = left + wait if wait > 5 else 0  # грузится дольше обычного: число только путало бы
        return {k: j[k] for k in ("id", "project", "only", "chat", "stage", "phrase", "attempt", "done", "total")} | {
            "left": max(0, round(left)), "stopping": j["stop"]}

    def state(self) -> dict:
        return {"model": "loading" if self.warming or self.tts.state == "loading" else self.tts.state, "modelError": self.model_error,
                "noCheck": self.no_check, "jobs": [self.view(j) for j in list(self.jobs)], "errors": self.errors}

    def close(self):
        self.tts.stop()
        self.stt.stop()

    # ── внутри ───────────────────────────────────────────────────────────────
    def _idle(self):
        while True:
            time.sleep(30)
            for w in (self.tts, self.stt):
                if not self.jobs and w.state == "ready" and time.time() - w.used > IDLE and w.lock.acquire(blocking=False):
                    try:
                        w.stop()
                    finally:
                        w.lock.release()

    def _loop(self):
        while True:
            with self.wake:
                while not self.jobs:
                    self.wake.wait()
                job = self.jobs[0]
                job["stage"] = "load"
            try:
                self._run(job)
                razgon.remember("server")
            except Oops as e:
                self._fault(job, e)
            except Exception as e:  # noqa: BLE001 — очередь не должна умереть
                log.exception("озвучка")
                full = isinstance(e, OSError) and e.errno == 28
                o = oops("disk_full") if full else Oops("Папка ролика недоступна", "Проверьте, что диск подключён, и озвучьте ещё раз.") if isinstance(e, OSError) else oops("fail")
                self._fault(job, o)
            finally:
                with self.wake:
                    if job in self.jobs:
                        self.jobs.remove(job)
                store.rev += 1

    def _fault(self, job, e: Oops):
        if job in self.jobs:  # остановленную озвучку ошибкой не пугаем
            self.errors[job["project"]] = {"title": e.title, "what": e.what}

    def _run(self, job):
        pid = job["project"]
        p = store.project(pid)
        todo = [ph["id"] for ph in p["phrases"] if (ph["id"] == job["only"] if job["only"] else ph.get("todo") or not store.has_sound(p, ph))]
        texts = {ph["id"]: ph["text"] for ph in p["phrases"]}
        job["total"], job["chars"] = len(todo), sum(len(texts[x]) for x in todo)
        if todo:
            store.check_folder(p["folder"])
            if self.tts.state != "ready":
                self.tts.ask("load", 900)
            if job not in self.jobs:
                return
        ahead = None  # следующая фраза, озвученная, пока проверялась предыдущая
        try:
            for x, after in zip(todo, todo[1:] + [None]):
                if job["stop"]:
                    break
                job["began"] = time.time()
                p = store.project(pid)
                first, ahead, trouble = ahead or self._voice(job, p, x, 1), None, None
                job["phrase"], job["attempt"], job["stage"] = first["no"], 1, "check"
                checking = self.pool.submit(self._check, first)
                if after and not job["stop"]:
                    try:
                        ahead = self._voice(None, p, after, 1)
                    except Exception as e:  # noqa: BLE001 — сначала сохраним готовую фразу, потом скажем об ошибке
                        trouble = e
                checking.result()
                self._put(pid, x, self._best(job, p, x, first))
                job["done"] += 1
                job["chars"] -= len(texts[x])
                spent = (time.time() - job["began"]) / max(10, len(texts[x]))
                old = store.settings()["rate"]
                store.set_settings(quiet=True, rate=round(old * 0.7 + spent * 0.3 if old else spent, 4))
                if trouble:
                    raise trouble
        finally:
            if ahead:
                ahead["tmp"].unlink(missing_ok=True)
        with store.lock:
            p = store.project(pid)
            store.layout(p)
            store.assemble(p)
            store.save(p)

    def _voice(self, job, p, phid, attempt) -> dict:
        """Одна попытка озвучить фразу. job=None — делаем впрок, показывать не нужно."""
        no, ph = next((i, ph) for i, ph in enumerate(p["phrases"], 1) if ph["id"] == phid)
        v, text = store.voice(p["voice"]), ph["text"]
        if job:
            job["phrase"], job["attempt"], job["stage"] = no, attempt, "voice"
        out = self.tmp / f"{uuid.uuid4().hex}.wav"
        ask = dict(text=text, ref=str(store.voice_file(v["id"])), ref_text=v["text"], mode=config.load()["mode"], out=str(out),
                   seed=random.randrange(1, 2 ** 31), max_seconds=round(len(text) / 7 + 4, 1), temperature=0.9 if attempt == 1 else 0.7)
        try:
            r = self.tts.ask("say", 300, **ask)
        except Oops as e:
            if getattr(e, "why", "") not in ("gpu_memory", "dead", "fail"):
                raise
            r = self.tts.ask("say", 300, **{**ask, "seed": ask["seed"] + 1})  # один раз пробуем заново
        strange = r["cut"] or r["seconds"] > len(text) / 6 + 3 or r["seconds"] < len(text) / 40
        return {"no": no, "tmp": out, "seconds": r["seconds"], "voice": v["id"], "text": text, "strange": strange,
                "ok": False if strange else None, "score": -0.5 if strange else 0.0, "heard": [], "missing": []}

    def _check(self, made):
        """Слушаем и сверяем с текстом. Не получилось послушать — фраза остаётся без оценки."""
        if not store.settings()["check"]:
            return
        try:
            heard = self.stt.ask("hear", 120, file=str(made["tmp"]))["text"]
        except Oops as e:
            log.warning("не сверилось: %s", e.title)
            self.no_check = e.title
            return
        self.no_check = ""
        made.update(textkit.compare(made["text"], heard))
        if made["strange"]:
            made["ok"], made["score"] = False, made["score"] - 0.5

    def _best(self, job, p, phid, best) -> dict:
        """Повторяем, пока не совпадёт, но не больше трёх попыток. Остаётся лучшая."""
        for k in range(2, TRIES + 1):
            if best["ok"] is not False or job["stop"]:
                break
            made = self._voice(job, p, phid, k)
            job["stage"] = "check"
            self._check(made)
            if made["ok"] is not False or made["score"] > best["score"]:
                made, best = best, made
            made["tmp"].unlink(missing_ok=True)
        return best

    def _put(self, pid, phid, made):
        with store.lock:
            p = store.project(pid)
            ph = next((x for x in p["phrases"] if x["id"] == phid), None)
            tmp = made.pop("tmp")
            if not ph:
                tmp.unlink(missing_ok=True)
                return
            n = max([v["n"] for v in ph["versions"]], default=0) + 1
            rel = store.place(p, p["phrases"].index(ph))
            if store.path_of(p, rel).exists():  # место занято прошлой версией: их разведёт раскладка
                rel = f"{store.PHRASES}/{uuid.uuid4().hex}.part"
            dst = store.path_of(p, rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(tmp), str(dst))
            made["score"] = round(made["score"], 3)
            del made["no"], made["strange"]
            made["bytes"] = store.size(dst)
            ph["versions"].append({"n": n, "file": rel, "at": store.now(), **made})
            ph["cur"], ph["todo"] = n, False
            store.save(p)
            store.layout(p)


def voice_check(engine: Engine, draft: dict):
    """Что сказано в записи и один ли там голос."""
    try:
        _voice_check(engine, draft)
    except Exception:  # noqa: BLE001
        log.exception("проверка записи")
        draft["error"] = "Запись не удалось проверить"
    finally:
        draft["text_ready"] = draft["ready"] = True


def _voice_check(engine, draft):
    try:
        draft["text"] = engine.stt.ask("hear", 300, file=draft["file"], beam=5)["text"]
    except Oops as e:
        draft["text"], draft["error"] = "", e.title
    draft["text_ready"] = True
    try:
        draft["alike"] = engine.tts.ask("speakers", 300, file=draft["file"])["alike"]
    except Oops:
        draft["alike"] = None
