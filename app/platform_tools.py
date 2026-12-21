"""То, что в Windows и на Mac делается по-разному: выбор папки, открыть папку, окно программы, сообщение об ошибке."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import config

WIN, MAC = sys.platform == "win32", sys.platform == "darwin"

PICK = """
import sys, tkinter
from tkinter import filedialog
try:
    import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception: pass
r = tkinter.Tk(); r.withdraw(); r.attributes('-topmost', True); r.update()
d = filedialog.askdirectory(parent=r, title='Папка ролика', initialdir=sys.argv[1] or None, mustexist=False)
sys.stdout.buffer.write((d or '').encode('utf-8'))
"""


def pick_folder(start: str = "") -> str:
    while start and not Path(start).is_dir():
        up = str(Path(start).parent)
        start = "" if up == start else up
    if MAC:
        r = subprocess.run(["osascript", "-e", 'POSIX path of (choose folder with prompt "Папка ролика")'], capture_output=True)
    else:
        r = subprocess.run([python(), "-c", PICK, start], capture_output=True, **config.NO_WINDOW)
        if r.returncode:
            raise OSError("окно выбора папки не открылось")
    out = r.stdout.decode("utf-8", "replace").strip()
    return str(Path(out)) if out else ""


def python() -> str:
    return sys.executable.replace("pythonw.exe", "python.exe")


def open_folder(path: Path):
    if WIN:
        os.startfile(path)  # noqa: S606 — путь берётся только из своих проектов
    else:
        subprocess.Popen(["open" if MAC else "xdg-open", str(path)])


def browser() -> str | None:
    if MAC:
        found = [f"/Applications/{n}.app/Contents/MacOS/{n}" for n in ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser")]
    elif WIN:
        roots = [os.environ.get(k, "") for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        tails = (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")
        found = [str(Path(r) / t) for t in tails for r in roots if r]
    else:
        found = [shutil.which(n) or "" for n in ("google-chrome", "chromium", "microsoft-edge")]
    return next((f for f in found if f and Path(f).exists()), None)


def open_window(url: str, profile: Path):
    """Своё окно без вкладок и адресной строки. Свой профиль: расширения и вкладки владельца не мешают."""
    b = browser()
    if not b:
        import webbrowser
        webbrowser.open(url)
        return
    subprocess.Popen([b, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1440,900", "--no-first-run",
                      "--no-default-browser-check", "--disable-background-networking", "--disable-sync", "--disable-extensions",
                      "--autoplay-policy=no-user-gesture-required"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def alert(title: str, text: str):
    if WIN:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10 | 0x10000)
    elif MAC:
        subprocess.run(["osascript", "-e", 'on run a\ndisplay dialog (item 2 of a) with title (item 1 of a) buttons {"OK"}\nend run', title, text])
    else:
        print(title, text, sep="\n", file=sys.stderr)
