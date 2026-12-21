"""Звук: чтение и запись WAV, обрезка тишины, склейка, оценка записи голоса."""
import os
import time
import wave
from pathlib import Path

import numpy as np

SR = 24000


class BadAudio(Exception):
    pass


def read(path) -> np.ndarray:
    """WAV 16 бит -> моно float32, 24 кГц."""
    try:
        with wave.open(str(path), "rb") as w:
            if w.getsampwidth() != 2 or w.getcomptype() != "NONE":
                raise BadAudio("Нужен обычный звуковой файл WAV")
            a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
            ch, sr = w.getnchannels(), w.getframerate()
    except (wave.Error, EOFError) as e:
        raise BadAudio("Файл со звуком повреждён") from e
    if ch > 1:
        a = a[: len(a) // ch * ch].reshape(-1, ch).mean(1)
    if sr != SR and len(a):
        a = np.interp(np.arange(int(len(a) * SR / sr)) * sr / SR, np.arange(len(a)), a).astype(np.float32)
    return a


def write(path, a: np.ndarray):
    """Пишем рядом и подменяем: оборванная запись не портит готовый файл."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())
        for k in range(6):  # файл может на мгновение держать плеер или антивирус
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if k == 5:
                    raise
                time.sleep(0.1 * (k + 1))
    finally:
        tmp.unlink(missing_ok=True)


def seconds(path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def levels(a: np.ndarray, ms: int = 20) -> np.ndarray:
    n = SR * ms // 1000
    if len(a) < n:
        return np.array([-90.0])
    f = a[: len(a) // n * n].reshape(-1, n)
    return 20 * np.log10(np.sqrt((f ** 2).mean(1)) + 1e-5)


def tidy(a: np.ndarray) -> np.ndarray:
    """Тишина по краям прочь, громкость фраз одинаковая, края без щелчков."""
    a = np.asarray(a, dtype=np.float32).flatten()
    if not len(a):
        return a
    a = a - a.mean()
    lv = levels(a)
    loud = np.where(lv > max(lv.max() - 38, -55))[0]
    if len(loud):
        n = SR // 50
        a = a[max(0, loud[0] * n - int(0.04 * SR)): (loud[-1] + 1) * n + int(0.12 * SR)]
    voiced = levels(a)
    voiced = voiced[voiced > voiced.max() - 25]
    gain = 10 ** ((-20 - 10 * np.log10(np.mean(10 ** (voiced / 10)))) / 20)
    a = a * min(gain, 0.95 / (np.abs(a).max() + 1e-6), 8.0)
    k = min(len(a) // 2, SR // 200)
    if k:
        a[:k] *= np.linspace(0, 1, k)
        a[-k:] *= np.linspace(1, 0, k)
    return a


def join(parts: list[tuple[np.ndarray, float]]) -> np.ndarray:
    """[(звук, пауза после него в секундах)]; после последней фразы паузы нет."""
    out = []
    for i, (a, pause) in enumerate(parts):
        out.append(a)
        if i < len(parts) - 1:
            out.append(np.zeros(int(pause * SR), np.float32))
    return np.concatenate(out) if out else np.zeros(0, np.float32)


def peaks(path, n: int) -> list[float]:
    a = np.abs(read(path))
    if not len(a):
        return [0.0] * n
    edge = np.linspace(0, len(a), n + 1).astype(int)
    p = np.array([a[x:max(y, x + 1)].max() if x < len(a) else 0 for x, y in zip(edge, edge[1:])])
    return [round(float(x), 3) for x in p / (p.max() + 1e-6)]


def best_part(a: np.ndarray, low=12.0, high=18.0) -> np.ndarray:
    """Из длинной записи берём кусок 12–18 секунд от паузы до паузы, где меньше тишины и перегруза."""
    if len(a) <= 20 * SR:
        return a
    lv = levels(a, 50)
    quiet = lv < np.percentile(lv, 90) - 22
    gaps, i = [0], 0
    while i < len(quiet):  # середины пауз от 0,2 секунды
        j = i
        while j < len(quiet) and quiet[j]:
            j += 1
        if j - i >= 4:
            gaps.append((i + j) // 2)
        i = max(j, i + 1)
    gaps.append(len(lv))
    best, score = None, -1e9
    for x in range(len(gaps)):
        for y in range(x + 1, len(gaps)):
            d = (gaps[y] - gaps[x]) * 0.05
            if d > high:
                break
            if d < low:
                continue
            part = lv[gaps[x]:gaps[y]]
            s = -100 * float(quiet[gaps[x]:gaps[y]].mean()) - 3 * float(part[part > part.max() - 25].std())
            if s > score:
                best, score = (gaps[x], gaps[y]), s
    n = SR // 20
    return a[best[0] * n: best[1] * n] if best else a[: int(high * SR)]


def judge(a: np.ndarray) -> dict:
    """Оценка записи: значение и цвет тега."""
    d = len(a) / SR
    lv = levels(a)
    top = float(np.percentile(lv, 90))
    floor = float(np.percentile(lv, 5))
    clipped = float((np.abs(a) > 0.985).mean())
    length = ("Мало", "red") if d < 3 else ("Можно лучше", "yellow") if d < 10 else ("Хорошо", "green")
    snr = top - floor
    noise = ("Тихо", "green") if snr >= 30 else ("Есть шум", "yellow") if snr >= 18 else ("Шумно", "red")
    volume = ("Перегруз", "red") if clipped > 0.001 else ("Слишком тихо", "red") if top < -45 else ("Тиховато", "yellow") if top < -34 else ("Хорошо", "green")
    rank = {"red": 0, "yellow": 1, "green": 2}
    worst = min((length, noise, volume), key=lambda x: rank[x[1]])
    total = worst if worst[1] == "red" else ("Можно лучше", "yellow") if worst[1] == "yellow" else ("Хорошо", "green")
    return {"seconds": round(d, 1), "length": length, "noise": noise, "volume": volume, "total": total}
