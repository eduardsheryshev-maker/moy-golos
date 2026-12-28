"""Быстрая копия библиотек: появляется целиком, работает вместо медленного диска и никогда не мешает программе."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
WORK = "import razgon; razgon.ahead('x'); import httpx, numpy, sys; print(httpx.__file__); razgon._done = True; "


@unittest.skipUnless(sys.platform == "win32", "только Windows")
class Razgon(unittest.TestCase):
    def run_py(self, code: str, base: str, fast: str | None = None) -> tuple[str, str]:
        env = {**os.environ, "MOY_GOLOS_FAST": fast or base, "PYTHONPATH": str(APP), "PYTHONUTF8": "1"}
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, encoding="utf-8", timeout=400)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip(), r.stderr

    def test_all(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as base:
            slow, err = self.run_py(WORK, base)
            self.assertNotIn(base.lower(), slow.lower())
            self.assertEqual(err, "")
            old = Path(base) / "старая"
            old.mkdir()
            (old / "env.txt").write_text(sys.prefix, encoding="utf-8")
            self.assertIn("копия готова", self.run_py(WORK + "razgon._remember('x')", base)[1])
            self.assertFalse(old.exists())  # копию прежней версии убрали
            home = next(p.parent for p in Path(base).glob("*/x.json"))
            self.assertTrue((home / "site" / "numpy.libs").is_dir() or not list(Path(slow).parent.parent.glob("numpy.libs")))
            self.assertEqual(list(home.glob("tmp-*")), [])
            fast, err = self.run_py(WORK + "assert numpy.linalg.inv(numpy.eye(3)).sum() == 3; import importlib.metadata as m; m.version('httpx')", base)
            self.assertTrue(fast.lower().startswith(str(home).lower()), fast)
            self.assertIn("копия на быстром диске", err)
            # чего в копии нет, берётся со старого места
            self.assertNotIn(base.lower(), self.run_py(WORK + "import yaml; print(yaml.__file__)", base)[0].splitlines()[-1].lower())
            # копию собрали не до конца: пользуемся старым местом, в следующий раз докапываем
            (home / "x.json").unlink()
            shutil.rmtree(home / "site" / "httpx")
            self.assertEqual(self.run_py(WORK, base)[0], slow)
            self.run_py(WORK + "razgon._remember('x')", base)
            self.assertEqual(self.run_py(WORK, base)[0], fast)
            # мусор вместо списка запуску не мешает
            for junk in ("", "{}", "[1]", json.dumps({"torch": False, "pages": {base + "/нет.dll": [[0, 5]], __file__: [[0, 5]]}})):
                (home / "x.json").write_text(junk, encoding="utf-8")
                self.run_py(WORK, base)

    def test_not_needed(self):
        """Системный диск или быстрый диск: ничего не копируем."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as base:
            code = f"import os; os.environ.pop('MOY_GOLOS_FAST'); os.environ['LOCALAPPDATA'] = {base!r}; import razgon; "
            env = "razgon.SITE = razgon.Path(os.environ['SystemDrive'] + '/x'); "
            self.assertEqual(self.run_py(code + env + "print(razgon._slow())", base)[0], "False")
            other = "razgon._seek = lambda d: {'C:': False, 'Q:': %s}.get(d, False); razgon.SITE = razgon.Path('Q:/x'); razgon.loaded(); razgon._took = %s; print(razgon._slow())"
            for seek, took, want in (("False", 500, "False"), ("True", 5, "True"), ("None", 30, "False"), ("None", 300, "True"), ("None", 5, "True")):
                self.assertEqual(self.run_py(code + other % (seek, took), base)[0], want, (seek, took))  # последний случай: диск уже запомнен как медленный


if __name__ == "__main__":
    unittest.main(verbosity=1)
