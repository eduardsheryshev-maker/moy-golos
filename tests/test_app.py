"""Проверка программы целиком: настоящий сервер, файлы и очередь, подменная только сама озвучка."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "app"))
import numpy as np  # noqa: E402

import audiokit  # noqa: E402

PORT = 8900


class Server:
    def __init__(self, base: Path, **env):
        cfg = base / "config.json"
        cfg.write_text(json.dumps({"tts_python": sys.executable, "stt_python": sys.executable, "tts_script": str(HERE / "fake_tts.py"),
                                   "stt_script": str(HERE / "fake_stt.py"), "hf_home": str(base)}), encoding="utf-8")
        self.env = {**os.environ, "MOY_GOLOS_DATA": str(base / "d"), "MOY_GOLOS_CONFIG": str(cfg), "MOY_GOLOS_PORT": str(PORT), "MOY_GOLOS_FAST": "0", "PYTHONUTF8": "1", **env}
        self.p = subprocess.Popen([sys.executable, str(ROOT / "app" / "server.py")], env=self.env)
        f = base / "d" / "port"
        for _ in range(1800):
            if f.exists():
                break
            time.sleep(0.05)
        time.sleep(0.05)
        self.url = f"http://127.0.0.1:{f.read_text()}"
        for _ in range(100):
            try:
                self("health")
                return
            except OSError:
                time.sleep(0.05)

    def __call__(self, path, body=None, method=None, headers=None, raw=False):
        data = body if isinstance(body, bytes) else None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(f"{self.url}/api/{path}", data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(r, timeout=120) as a:
                b = a.read()
                return b if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            return {"code": e.code, **json.loads(e.read())}

    def wait(self, pid, seconds=90):
        end = time.time() + seconds
        while time.time() < end:
            p = self(f"project/{pid}")
            if not p["job"]:
                return p
            time.sleep(0.03)
        raise AssertionError("озвучка не закончилась")

    def stop(self):
        self.p.kill()
        self.p.wait()


def sample(seconds=12, noise=0.0002) -> bytes:
    f = Path(tempfile.mkdtemp()) / "a.wav"
    t = np.arange(int(seconds * audiokit.SR)) / audiokit.SR
    a = 0.2 * np.sin(2 * np.pi * 180 * t) * (np.sin(2 * np.pi * 1.5 * t) > -0.3) + np.random.default_rng(1).normal(0, noise, len(t))
    audiokit.write(f, a.astype(np.float32))
    b = f.read_bytes()
    shutil.rmtree(f.parent)
    return b


class App(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp(prefix="moygolos-"))
        cls.s = Server(cls.base)
        d = cls.s("voice-draft", sample())
        for _ in range(100):
            d = cls.s("voice-draft/" + d["id"])
            if d["ready"]:
                break
            time.sleep(0.05)
        cls.draft = d
        cls.voice = cls.s("voices", {"draft": d["id"], "name": "Мой", "text": d["text"], "allowed": True})["id"]

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()
        shutil.rmtree(cls.base, ignore_errors=True)

    def folder(self, name):
        return str(self.base / "Ролики" / name)

    def speak(self, text, name, **kw):
        r = self.s("speak", {"text": text, "name": name, "folder": self.folder(name), **kw})
        self.assertIn("project", r, r)
        return self.s.wait(r["project"])

    def test_voice(self):
        self.assertEqual(self.draft["text"], "Проверочная запись голоса.")
        self.assertEqual(self.draft["speakers"], ["Один", "green"])
        st = self.s("state")
        self.assertEqual((st["voices"][0]["name"], st["settings"]["main_voice"]), ("Мой", self.voice))
        short = self.s("voice-draft", sample(2))
        self.assertEqual(short["quality"]["length"], ["Мало", "red"])
        self.assertEqual(self.s("voices", {"draft": short["id"], "allowed": True})["title"], "Запись слишком короткая")
        self.assertEqual(self.s("voices", {"draft": short["id"]})["title"], "Нужно разрешение на голос")
        self.assertEqual(self.s("voice-draft", b"garbage")["code"], 400)
        long = self.s("voice-draft", sample(70))
        self.assertTrue(12 <= long["quality"]["seconds"] <= 18, long["quality"])
        v2 = self.s("voices", {"draft": long["id"], "name": "мой", "allowed": True})
        self.assertEqual(self.s("state")["voices"][-1]["name"], "мой 2")
        self.assertEqual(self.s("voice/" + v2["id"], {"name": "Запасной"})["name"], "Запасной")
        self.s("voice/" + v2["id"], method="DELETE")
        self.assertEqual(len(self.s("state")["voices"]), 1)

    def test_files_and_pauses(self):
        p = self.speak("Первая фраза. Вторая фраза.\n\nТретья фраза после паузы.", "Файлы", gap=0.5, para=1.5)
        f = Path(p["folder"])
        self.assertTrue(p["ready"])
        self.assertEqual(sorted(x.name for x in (f / "Фразы").iterdir()), ["01.wav", "02.wav", "03.wav"])
        total = sum(audiokit.seconds(f / "Фразы" / f"0{i}.wav") for i in (1, 2, 3)) + 0.5 + 1.5
        self.assertAlmostEqual(audiokit.seconds(f / "ozvuchka.wav"), total, 2)
        with wave.open(str(f / "ozvuchka.wav")) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (24000, 1, 2))
        self.assertEqual((f / "tekst.txt").read_text(encoding="utf-8"), "Первая фраза. Вторая фраза.\n\nТретья фраза после паузы.")
        self.assertTrue(all(ph["versions"][0]["ok"] for ph in p["phrases"]))
        p = self.s("project/" + p["id"], {"gap": 1.0})
        self.assertAlmostEqual(p["full"]["seconds"], total + 0.5, 1)
        self.assertGreater(len(self.s(f"audio/{p['id']}/full/0", raw=True)), 1000)
        self.assertEqual(len(self.s(f"peaks/{p['id']}/full/0?bars=50")["peaks"]), 50)

    def test_edit_keeps_good_phrases(self):
        p = self.speak("Раз фраза. Два фраза. Три фраза.", "Правки")
        was = {ph["text"]: ph["versions"][0]["at"] for ph in p["phrases"]}
        ids = [ph["id"] for ph in p["phrases"]]
        p = self.speak("Раз фраза. Два совсем другая. Три фраза. Новая четвёртая.", "Правки")
        self.assertEqual([ph["id"] for ph in p["phrases"]][:3], ids)
        self.assertEqual([len(ph["versions"]) for ph in p["phrases"]], [1, 2, 1, 1])
        self.assertEqual(p["phrases"][0]["versions"][0]["at"], was["Раз фраза."])
        f = Path(p["folder"])
        self.assertEqual(sorted(x.name for x in (f / "Прошлые версии").iterdir()), ["02-1.wav"])
        p = self.speak("Три фраза.", "Правки")  # всё лишнее ушло в прошлые версии, ничего не потеряно
        self.assertEqual(len(p["dropped"]), 4)
        self.assertEqual([x.name for x in (f / "Фразы").iterdir()], ["01.wav"])
        self.assertGreater(self.s("clean-versions", {"project": p["id"]})["freed"], 0)
        self.assertFalse((f / "Прошлые версии").exists())
        self.assertEqual(self.s("project/" + p["id"])["sizes"]["old"], 0)

    def test_redo_and_back(self):
        p = self.speak("Одна фраза. Другая фраза.", "Переозвучка")
        ph = p["phrases"][1]["id"]
        self.s(f"project/{p['id']}/phrase/{ph}/redo", {"text": "Другая фраза подлиннее прежней."})
        q = self.s.wait(p["id"])
        self.assertEqual((q["phrases"][1]["cur"], q["phrases"][1]["text"]), (2, "Другая фраза подлиннее прежней."))
        self.assertGreater(q["full"]["seconds"], p["full"]["seconds"])
        self.assertIn("подлиннее", q["text"])
        b = self.s(f"project/{p['id']}/phrase/{ph}/version", {"n": 1})
        self.assertEqual((b["phrases"][1]["text"], b["full"]["seconds"]), ("Другая фраза.", p["full"]["seconds"]))
        f = Path(p["folder"])
        self.assertAlmostEqual(audiokit.seconds(f / "Фразы" / "02.wav"), 13 / 15, 2)
        self.assertEqual([x.name for x in (f / "Прошлые версии").iterdir()], ["02-2.wav"])
        d = self.s(f"project/{p['id']}/phrase/{ph}", method="DELETE")
        self.assertEqual((len(d["phrases"]), len(d["dropped"]), d["text"]), (1, 2, "Одна фраза."))
        self.assertEqual(self.s(f"project/{p['id']}/phrase/{d['phrases'][0]['id']}", method="DELETE")["code"], 400)

    def test_check_retries(self):
        p = self.speak("Это СПЕРВА не получится совсем. Это ВСЕГДА не получится совсем.", "Сверка")
        a, b = (ph["versions"][0] for ph in p["phrases"])
        self.assertTrue(a["ok"])
        self.assertFalse(b["ok"])
        self.assertEqual(b["missing"], ["не"])
        self.assertTrue(p["ready"])
        self.assertEqual(next(x for x in self.s("state")["projects"] if x["id"] == p["id"])["listen"], 1)

    def test_errors(self):
        p = self.speak("Хорошая фраза. Тут НЕТ ПАМЯТИ на карте. Ещё фраза.", "Ошибка")
        self.assertEqual(p["error"]["title"], "Не хватает памяти видеокарты")
        self.assertFalse(p["ready"])
        self.assertEqual([ph["todo"] for ph in p["phrases"]], [False, True, True])
        p = self.speak("Хорошая фраза. Ещё фраза.", "Ошибка")
        self.assertTrue(p["ready"])
        self.assertIsNone(p["error"])
        p = self.speak("Тут ПАДЕНИЕ процесса.", "Падение")
        self.assertEqual(p["error"]["title"], "Озвучка прервалась")
        p = self.speak("После падения работает.", "Падение")
        self.assertTrue(p["ready"])
        self.assertEqual(self.s("speak", {"text": "  "})["title"], "Текста нет")
        self.assertEqual(self.s("speak", {"text": "Да", "folder": "папка"})["title"], "Укажите папку полностью")
        self.assertIn("Есть такие: Мой", self.s("speak", {"text": "Да", "voice": "Петя"})["what"])
        self.assertEqual(self.s("project/00000000")["code"], 404)
        self.assertEqual(self.s("project/..%2f..%2fx")["code"], 404)

    def test_foreign_files_survive(self):
        f = Path(self.folder("Чужое"))
        (f / "Фразы").mkdir(parents=True)
        (f / "ozvuchka.wav").write_bytes(b"mine")
        (f / "Фразы" / "01.wav").write_bytes(b"mine too")
        (f / "ролик.mp4").write_bytes(b"video")
        p = self.speak("Одна фраза.", "Чужое")
        self.assertTrue(p["ready"])
        self.assertEqual((f / "ozvuchka (прежний).wav").read_bytes(), b"mine")
        self.assertEqual((f / "Фразы" / "01 (прежний).wav").read_bytes(), b"mine too")
        self.assertEqual(self.s("project/" + p["id"], method="DELETE"), {})
        self.assertEqual(sorted(x.name for x in f.iterdir()), ["ozvuchka (прежний).wav", "Фразы", "ролик.mp4"])

    def test_move_and_rename(self):
        p = self.speak("Переезд фразы.", "Переезд")
        old, new = Path(p["folder"]), self.folder("Новое место")
        q = self.s("project/" + p["id"], {"folder": new, "name": "Переехал"})
        self.assertEqual((q["folder"], q["name"]), (new, "Переехал"))
        self.assertTrue((Path(new) / "ozvuchka.wav").exists())
        self.assertFalse(old.exists())
        self.assertGreater(len(self.s(f"audio/{p['id']}/full/0", raw=True)), 1000)
        busy = self.s("projects", {"name": "Ещё", "folder": new})
        self.assertEqual(busy["title"], "Эта папка уже занята")

    def test_lost_file(self):
        p = self.speak("Файл пропадёт. Файл останется.", "Пропажа")
        f = Path(p["folder"])
        (f / "Фразы" / "01.wav").unlink()
        (f / "ozvuchka.wav").unlink()
        q = self.s("project/" + p["id"])
        self.assertTrue(q["fullLost"] and q["phrases"][0]["todo"])
        self.s(f"project/{p['id']}/again", {})
        q = self.s.wait(p["id"])
        self.assertTrue((f / "ozvuchka.wav").exists() and (f / "Фразы" / "01.wav").exists())
        self.assertFalse(q["phrases"][0]["todo"])

    def test_foreign_site_blocked(self):
        self.assertEqual(self.s("state", headers={"Origin": "https://evil.example"})["code"], 403)
        self.assertEqual(self.s("state", headers={"Host": "evil.example"})["code"], 403)
        self.assertEqual(self.s("stop", {}, headers={"Sec-Fetch-Site": "cross-site"})["code"], 403)
        self.assertEqual(self.s("state", headers={"Origin": self.s.url})["settings"]["theme"], "dark")
        self.assertEqual(self.s("state", headers={"Origin": "null"})["code"], 403)
        for path in ("..%2fapp%2fserver.py", "..%5capp%5cserver.py", "C:%5cWindows%5cwin.ini", "index.html%00.js", "docs", "openapi.json"):
            with self.subTest(path), self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(self.s.url + "/" + path)
            self.assertEqual(e.exception.code, 404)

    def cli(self, *a, text=""):
        r = subprocess.run([sys.executable, str(ROOT / "app" / "ozvuchit.py"), *a], input=text.encode(), capture_output=True, env=self.s.env, timeout=60)
        return r.returncode, r.stdout.decode("utf-8") + r.stderr.decode("utf-8")

    def test_chat_cli(self):
        f = self.folder("Из чата")
        code, out = self.cli("--name", "Из чата", "--folder", f, "--chat", "Сценаристы", text="Привет из чата. Это ВСЕГДА не получится.")
        self.assertEqual(code, 0, out)
        self.assertIn(str(Path(f) / "ozvuchka.wav"), out)
        self.assertIn("02. Это ВСЕГДА не получится.", out)
        row = next(r for r in self.s("chats")["rows"] if r["chat"] == "Сценаристы")
        self.assertEqual((row["name"], row["count"], row["alive"]), ("Из чата", 1, True))
        self.assertEqual(self.cli("--redo", "1", "--name", "Из чата")[0], 0)
        self.assertEqual(self.cli("--status", "--name", "Нет такого")[0], 1)
        self.s("settings", {"chats": False})
        code, out = self.cli("--name", "Другой", text="Текст.")
        self.s("settings", {"chats": True})
        self.assertEqual(code, 1)
        self.assertIn("Озвучка из чатов выключена", out)

    def test_chat_mcp(self):
        p = subprocess.Popen([sys.executable, str(ROOT / "app" / "mcp_server.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=self.s.env)

        def ask(n, method, **params):
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}).encode() + b"\n")
            p.stdin.flush()
            r = json.loads(p.stdout.readline())
            self.assertEqual(r["id"], n)
            return r
        self.assertEqual(ask(1, "initialize", protocolVersion="2025-06-18")["result"]["protocolVersion"], "2025-06-18")
        p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        self.assertEqual(len(ask(2, "tools/list")["result"]["tools"]), 5)
        call = lambda n, tool, **a: ask(n, "tools/call", name=tool, arguments=a)["result"]  # noqa: E731
        r = call(3, "ozvuchit", text="Фраза из коннектора.", name="Коннектор", folder=self.folder("Коннектор"), chat="Идеи")
        self.assertFalse(r["isError"], r)
        self.assertIn("Готово: «Коннектор»", r["content"][0]["text"])
        self.assertIn("Готово", call(4, "status", name="Коннектор")["content"][0]["text"])
        self.assertFalse(call(5, "pereozvuchit", name="Коннектор", number=1, chat="Идеи")["isError"])
        self.assertTrue(call(6, "pereozvuchit", name="Коннектор", number=9, chat="Идеи")["isError"])
        self.assertIn("Мой (основной)", call(7, "golosa")["content"][0]["text"])
        self.assertIn("Коннектор", call(8, "proekty")["content"][0]["text"])
        self.assertIn("error", ask(9, "tools/call", name="rm", arguments={}))
        self.assertIn("error", ask(10, "nope"))
        p.stdin.close()
        self.assertEqual(p.wait(10), 0)
        p.stdout.close()

    def test_second_start(self):
        first = self.s("health")["pid"]
        p = subprocess.Popen([sys.executable, str(ROOT / "app" / "server.py")], env=self.s.env)
        self.assertEqual(p.wait(60), 0)  # вторая копия тихо закрылась, первая работает
        self.assertEqual(self.s("health")["pid"], first)

    def test_draft_kept(self):
        text = "Черновик, который жалко потерять."
        self.s("settings", {"draft": {"text": text, "project": "", "voice": self.voice}})
        self.assertEqual(self.s("state")["settings"]["draft"]["text"], text)  # новое окно видит то же
        self.s("settings", {"draft": {"text": "", "project": "", "voice": ""}})

    def test_busy_files(self):
        p = self.speak("Раз фраза. Два фраза. Три фраза.", "Занято")
        f = Path(p["folder"])
        with open(f / "Фразы" / "03.wav", "rb"):
            r = self.s(f"project/{p['id']}/phrase/{p['phrases'][0]['id']}", method="DELETE")
        self.assertEqual((r["code"], r["title"]), (409, "Файл занят другой программой"))
        self.assertEqual(len(self.s("project/" + p["id"])["phrases"]), 3)
        with open(f / "ozvuchka.wav", "rb"):  # общий файл открыт в монтажке
            self.s(f"project/{p['id']}/phrase/{p['phrases'][0]['id']}/redo", {"text": "Раз фраза подлиннее."})
            q = self.s.wait(p["id"])
        self.assertEqual(q["error"]["title"], "Файл занят другой программой")
        self.assertTrue(q["voiced"] and not q["ready"])
        self.assertTrue(self.s(f"project/{p['id']}/assemble", {})["ok"])
        q = self.s("project/" + p["id"])
        self.assertTrue(q["ready"] and not q["error"])
        self.assertGreater(q["full"]["seconds"], p["full"]["seconds"])
        with open(f / "Прошлые версии" / "01-1.wav", "rb"):
            self.assertEqual(self.s("clean-versions", {"project": p["id"]})["code"], 409)
        self.assertGreater(self.s("clean-versions", {"project": p["id"]})["freed"], 0)

    def test_new_text_failed(self):
        p = self.speak("Раз фраза. Два фраза.", "Сбой")
        q = self.speak("Раз фраза. Тут НЕТ ПАМЯТИ опять.", "Сбой")
        self.assertFalse(q["ready"] or q["voiced"])
        self.assertTrue(q["phrases"][1]["todo"])
        code, out = self.cli("--status", "--name", "Сбой")
        self.assertNotIn("Готово", out)

    def test_storage(self):
        self.speak("Место на диске.", "Место")
        for _ in range(200):
            d = self.s("storage")
            self.assertNotIn("code", d)
            if d["program"] is not None:
                break
            time.sleep(0.1)
        self.assertGreater(d["program"], 0)
        self.assertEqual(d["total"], d["program"] + d["model"] + d["stt"] + d["voices"] + sum(p["all"] for p in d["projects"]))


class Queue(unittest.TestCase):
    def test_stop_busy_restart(self):
        base = Path(tempfile.mkdtemp(prefix="moygolos-"))
        s = Server(base, FAKE_SLOW="0.3", FAKE_DEAF="1")
        try:
            d = s("voice-draft", sample())
            v = s("voices", {"draft": d["id"], "name": "Мой", "text": "Текст", "allowed": True})["id"]
            a = s("speak", {"text": " ".join(f"Фраза номер {x}." for x in "абвгдежз"), "name": "Долгий", "folder": str(base / "а")})["project"]
            b = s("speak", {"text": "Вторая в очереди.", "name": "Следом", "folder": str(base / "б")})["project"]
            self.assertEqual(s(f"project/{b}")["job"]["stage"], "wait")
            self.assertEqual(s("speak", {"text": "Нет.", "project": a})["code"], 409)
            self.assertEqual(s(f"project/{a}", method="DELETE")["code"], 409)
            self.assertEqual(s(f"voice/{v}", method="DELETE")["code"], 409)
            while not (s(f"project/{a}")["job"] or {"done": 9})["done"]:
                time.sleep(0.05)
            s("stop", {"project": a})
            p = s.wait(a)
            made = sum(not x["todo"] for x in p["phrases"])
            self.assertTrue(0 < made < 8, made)
            self.assertIsNone(p["phrases"][0]["versions"][0]["ok"])  # сверка недоступна, а озвучка идёт
            self.assertTrue(s.wait(b)["ready"])
            self.assertEqual(s("state")["noCheck"], "Не найдены файлы модели")
            s.stop()  # как будто выключили компьютер: сделанное остаётся
            s = Server(base, FAKE_SLOW="0.01", MOY_GOLOS_QUIET="6")
            self.assertEqual(sum(not x["todo"] for x in s(f"project/{a}")["phrases"]), made)
            s(f"project/{a}/again", {})
            self.assertTrue(s.wait(a)["ready"])
            self.assertEqual(s.p.wait(30), 0)  # окна нет — программа закрылась сама
            self.assertFalse((base / "d" / "port").exists())
        finally:
            s.stop()
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=1)
