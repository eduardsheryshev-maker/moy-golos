"""Сохранность файлов: обрывы, занятые файлы, отключённые диски. Без сервера и озвучки."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))
import numpy as np  # noqa: E402

import audiokit  # noqa: E402
import server  # noqa: E402
import store  # noqa: E402
import textkit  # noqa: E402

store.os.fsync = lambda fd: None  # здесь важен порядок записи, а не ожидание диска


class Power(BaseException):
    """Выключили свет."""


class Files(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="moygolos-"))
        store.DATA = self.base / "d"
        self.reopen()

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def reopen(self):
        store._mem.clear()
        store._seen.clear()

    def make(self, text, folder="Ролик", old=()):
        """Проект с озвученными фразами. old — номера фраз, у которых есть ещё и прошлая версия."""
        p = store.add_project(folder, str(self.base / folder))
        p["text"] = textkit.clean(text)
        store.set_text(p, textkit.split(text), "v")
        for i, ph in enumerate(p["phrases"]):
            for n in ([1, 2] if i in old else [1]):
                self.sound(p, ph, n, 0.1 * (i + 1) + 0.03 * n)
        store.layout(p)
        self.assertTrue(store.assemble(p))
        return store.save(p)

    def sound(self, p, ph, n, seconds):
        rel = f"{store.PHRASES}/new-{ph['id']}-{n}.wav"
        store.path_of(p, rel).parent.mkdir(parents=True, exist_ok=True)
        audiokit.write(store.path_of(p, rel), np.full(int(seconds * audiokit.SR), 0.1, np.float32))
        ph["versions"].append({"n": n, "file": rel, "text": ph["text"], "voice": "v", "seconds": seconds, "ok": True, "bytes": store.size(store.path_of(p, rel))})
        ph["cur"], ph["todo"] = n, False

    def whole(self, p):
        """Каждая версия лежит на своём месте и это тот самый звук."""
        for v in store.all_versions(p):
            self.assertEqual(store.size(store.path_of(p, v["file"])), v["bytes"], v["file"])
        self.assertNotIn("moving", p)
        self.assertEqual([x.name for x in (Path(p["folder"]) / store.PHRASES).glob("*.part")], [])

    def test_power_off_at_any_moment(self):
        real_move, real_save = store._move, store.save_json
        step = 0
        while True:
            left = [step]

            def tick():
                if left[0] == 0:
                    raise Power
                left[0] -= 1

            def move(a, b):
                tick()
                real_move(a, b)

            def save(*a, **k):
                tick()
                real_save(*a, **k)
            p = self.make("Раз. Два. Три.", f"Обрыв {step}", old=(1,))
            pid = p["id"]
            p["phrases"][0], p["phrases"][2] = p["phrases"][2], p["phrases"][0]
            p["phrases"][1]["cur"] = 1
            store._move, store.save_json = move, save
            try:
                store.layout(p)
                over = True
            except Power:
                over = False
            finally:
                store._move, store.save_json = real_move, real_save
            self.reopen()
            store.recover()
            self.whole(store.project(pid))
            if over:
                break
            step += 1
        self.assertGreater(step, 8)

    def test_busy_file_changes_nothing(self):
        p = self.make("Раз. Два. Три.")
        was = json.dumps(p["phrases"])
        q = store.project(p["id"])
        q["dropped"] = q["phrases"].pop(0)["versions"]
        with open(store.path_of(p, "Фразы/03.wav"), "rb"):
            with self.assertRaises(store.Oops) as e:
                store.layout(q)
        self.assertEqual(e.exception.title, "Файл занят другой программой")
        now = store.project(p["id"])
        self.assertEqual(json.dumps(now["phrases"]), was)
        self.whole(now)

    def test_busy_full_file(self):
        p = self.make("Раз. Два.", old=(0,))
        p["phrases"][0]["cur"] = 1
        store.layout(p)
        with open(store.path_of(p, store.FULL), "rb"):
            with self.assertRaises(store.Oops):
                store.assemble(p)
        self.assertFalse(store.done(p))  # устаревший общий файл за готовый не выдаём
        self.assertTrue(store.voiced(p) and store.assemble(p) and store.done(p))

    def test_new_text_is_not_ready(self):
        p = self.make("Раз. Два.")
        store.set_text(p, textkit.split("Раз. Совсем другое."), "v")
        self.assertFalse(store.done(p) or store.assemble(p))
        store.set_text(p, textkit.split("Раз. Два."), "v")  # вернули прежний текст: звук прежний
        self.assertTrue(store.voiced(p))
        store.set_text(p, textkit.split("Раз. Два."), "другой")
        self.assertFalse(store.voiced(p))

    def test_folder_disconnected(self):
        p = self.make("Раз. Два.")
        away = self.base / "Унесли"
        Path(p["folder"]).rename(away)
        with self.assertRaises(store.Oops) as e:
            store.layout(p)
        self.assertEqual(e.exception.title, "Папка ролика недоступна")
        with self.assertRaises(store.Oops) as e:
            store.move_project(p["id"], str(self.base / "Пустая"))
        self.assertEqual(e.exception.title, "Прежняя папка недоступна")
        q = store.move_project(p["id"], str(away))  # указали, куда унесли
        self.whole(q)
        self.assertTrue(store.done(q) and store.path_of(q, store.FULL).exists())

    def test_move_keeps_foreign(self):
        p = self.make("Раз. Два.", old=(0,))
        to = self.base / "Ролик 2"
        (to / "Фразы").mkdir(parents=True)
        (to / "ozvuchka.wav").write_bytes(b"mine")
        (to / "Фразы" / "01.wav").write_bytes(b"mine too")
        q = store.move_project(p["id"], str(to))
        self.whole(q)
        self.assertEqual((to / "ozvuchka (прежний).wav").read_bytes(), b"mine")
        self.assertEqual((to / "Фразы" / "01 (прежний).wav").read_bytes(), b"mine too")
        same = store.move_project(p["id"], str(to).upper())
        self.whole(same)

    def test_program_moved(self):
        was, now, root = self.base / "Мой голос", self.base / "Новое место (2)", store.ROOT
        try:
            store.ROOT = was
            inside, apart = self.make("Раз. Два.", "Мой голос/Проекты/Внутри", old=(0,)), self.make("Три.", "Ролик")
            store.settle()
            self.assertEqual(store.project(inside["id"])["folder"], inside["folder"])
            was.rename(now)
            store.ROOT = now
            store.settle()
            self.reopen()
            p = store.project(inside["id"])
            self.assertEqual(Path(p["folder"]), now / "Проекты" / "Внутри")
            self.whole(p)
            self.assertEqual(store.project(apart["id"])["folder"], apart["folder"])
            self.assertFalse(was.exists())
        finally:
            store.ROOT = root

    def test_text_lines_stay(self):
        text = "Раз два.\nТри четыре. Пять.\n\nШесть.\n\nСемь."
        p = self.make(text)
        swap = lambda i, t: server.new_text(p, p["phrases"][i], t)  # noqa: E731
        self.assertEqual(swap(1, "Новая."), text.replace("Три четыре.", "Новая."))
        self.assertEqual(swap(2, ""), "Раз два.\nТри четыре.\n\nШесть.\n\nСемь.")
        self.assertEqual(swap(3, ""), "Раз два.\nТри четыре. Пять.\n\nСемь.")
        self.assertEqual(swap(4, ""), "Раз два.\nТри четыре. Пять.\n\nШесть.")
        self.assertEqual(swap(0, ""), "Три четыре. Пять.\n\nШесть.\n\nСемь.")

    def test_broken_description(self):
        p = self.make("Раз.")
        f = store._pfile(p["id"])
        f.write_text("", encoding="utf-8")
        self.reopen()
        self.assertEqual(store.projects(), [])
        self.assertEqual(len(list(f.parent.glob("*.broken-*"))), 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
