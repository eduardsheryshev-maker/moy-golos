"""Текст: деление на фразы, чистка перед озвучкой, сверка услышанного с написанным."""
import re
from difflib import SequenceMatcher

MAX_PHRASE = 240  # знаков; длиннее модель читает менее ровно, поэтому делим по запятым

ABBR = {"г", "гг", "ул", "д", "кв", "стр", "рис", "им", "др", "пр", "т", "тыс", "млн", "млрд", "руб", "коп",
        "см", "напр", "проф", "акад", "св", "ок", "мин", "сек", "ст", "п", "пп", "н", "э", "е", "к", "с"}
END = re.compile(r"[.!?…]+[»\"”')\]]*(?=\s|$)")


def clean(text: str) -> str:
    """То, что нельзя прочитать вслух: разметка, эмодзи, значки ударения."""
    text = text.replace("\u0301", "").replace("\u00ad", "").replace("\ufeff", "")
    text = re.sub(r"\[([^\]]+)\]\(\S+?\)", r"\1", text)  # ссылка markdown -> её подпись
    text = re.sub(r"(?m)^[ \t]*(?:#{1,6}|>|[-*+•])\s+", "", text)
    text = re.sub(r"[*_`#~<>|\\{}\[\]]", "", text)
    text = "".join(c for c in text if not (0x1F000 <= ord(c) <= 0x1FAFF or 0x2600 <= ord(c) <= 0x27BF or ord(c) in (0xFE0F, 0x200D, 0x20E3)))
    return re.sub(r"[ \t\u00a0\u202f]+", " ", text).strip()


def _sentences(line: str) -> list[str]:
    out, start = [], 0
    for m in END.finditer(line):
        rest = line[m.end():].lstrip()
        if m.group().startswith(".") and not m.group().startswith("..") and rest:
            word = re.search(r"([\w]+)$", line[start:m.start()])
            w = word.group(1) if word else ""
            if w.lower() in ABBR and not (w.lower() in {"г", "руб", "др", "д", "п"} and rest[0].isupper()):
                continue
            if len(w) == 1 and w.isupper():  # инициалы: А. С. Пушкин
                continue
            if w.isdigit() and start == line.rfind(w, start, m.start()):  # «1. Пункт»
                continue
        if rest and rest[0].islower():  # «Что?» спросил он
            continue
        out.append(line[start:m.end()].strip())
        start = m.end()
    out.append(line[start:].strip())
    return [s for s in out if re.search(r"\w", s)]


def _cut_long(s: str) -> list[str]:
    if len(s) <= MAX_PHRASE:
        return [s]
    marks = [m.end() for m in re.finditer(r"[,;:—–](?=\s)", s)] or [m.end() for m in re.finditer(r"\s", s)]
    if not marks:  # сплошная строка без пробелов
        return [s[i:i + MAX_PHRASE] for i in range(0, len(s), MAX_PHRASE)]
    good = [i for i in marks if 40 <= i <= len(s) - 40] or marks
    at = min(good, key=lambda i: abs(i - len(s) / 2))
    a, b = s[:at].strip(), s[at:].strip()
    return _cut_long(a) + _cut_long(b) if a and b else [s]


def split(text: str) -> list[dict]:
    """Фразы по порядку: {"text", "para"}; para — после фразы была пустая строка."""
    out = []
    for block in re.split(r"\n[ \t]*\n\s*", text.replace("\r\n", "\n").replace("\r", "\n")):
        n = len(out)
        for line in block.split("\n"):
            for s in _sentences(clean(line)):
                out += [{"text": p, "para": False} for p in _cut_long(s)]
        if len(out) > n:
            out[-1]["para"] = True
    if out:
        out[-1]["para"] = False
    return out


# ── сверка ───────────────────────────────────────────────────────────────────
U = "ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать".split()
T = "_ _ двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split()
H = "_ сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот".split()


def number(n: int) -> str:
    if n == 0:
        return U[0]
    out = []
    for size, forms, fem in ((10**9, ("миллиард", "миллиарда", "миллиардов"), False), (10**6, ("миллион", "миллиона", "миллионов"), False),
                             (1000, ("тысяча", "тысячи", "тысяч"), True), (1, None, False)):
        k, n = divmod(n, size)
        if not k:
            continue
        h, r = divmod(k, 100)
        if h:
            out.append(H[h])
        if r >= 20:
            out.append(T[r // 10])
            r %= 10
        if r:
            out.append({1: "одна", 2: "две"}.get(r, U[r]) if fem else U[r])
        if forms:
            last = k % 10 if not 10 < k % 100 < 20 else 0
            out.append(forms[0] if last == 1 else forms[1] if 1 < last < 5 else forms[2])
    return " ".join(out)


LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", "эй би си ди и эф джи эйч ай джей кей эл эм эн оу пи кью ар эс ти ю ви дабл-ю экс уай зед".split()))
PAIRS = [("sch", "ш"), ("sh", "ш"), ("ch", "ч"), ("ck", "к"), ("ph", "ф"), ("th", "т"), ("oo", "у"), ("ee", "и"), ("ea", "и"), ("qu", "кв"), ("x", "кс")]
SINGLE = dict(zip("abcdefghijklmnopqrstuvwyz", "а б к д е ф г х и дж к л м н о п к р с т у в в и з".split()))
SIGNS = {"%": " процентов ", "$": " долларов ", "€": " евро ", "₽": " рублей ", "№": " номер ", "+": " плюс ", "&": " и "}


def _latin(w: str) -> str:
    if len(w) <= 4 and not re.search(r"[aeiouy]", w) or len(w) <= 2:
        return "".join(LETTERS[c].replace("-", "") for c in w)
    for a, b in PAIRS:
        w = w.replace(a, b)
    return "".join(SINGLE.get(c, c) for c in w)


def words(text: str) -> list[tuple[str, str]]:
    """[(как сравниваем, как показать)]"""
    out = []
    for raw in re.sub(r"(?<=\d)[\s\u00a0\u202f](?=\d{3}\b)", "", clean(text)).split():
        s = raw.lower().replace("ё", "е")
        for k, v in SIGNS.items():
            s = s.replace(k, v)
        s = re.sub(r"\d+", lambda m: f" {number(int(m.group()))} " if len(m.group()) < 13 else m.group(), s)
        s = re.sub(r"[a-z]+", lambda m: _latin(m.group()), s)
        parts = re.findall(r"\w+", s.replace("-", ""))
        out += [(p, raw) for p in parts]
    return out


def _like(a: str, b: str) -> float:
    return 1.0 if a == b else SequenceMatcher(None, a, b, autojunk=False).ratio()


def compare(want: str, heard: str) -> dict:
    """score 0..1, ok, heard: [[слово, подозрительное]], missing: [слова, которых не слышно]."""
    a, b = words(want), words(heard)
    if not a:
        return {"score": 1.0, "ok": True, "heard": [], "missing": []}
    n, m = len(a), len(b)
    # Ход (di, dj): сколько слов съели с каждой стороны. 2-3 к 1 — «джи пи ти» и «GPT», слитно и раздельно.
    moves = [(1, 1), (1, 2), (2, 1), (1, 3), (3, 1), (1, 0), (0, 1)]
    cost = {(0, 0): (0.0, None, 1.0)}
    for i in range(n + 1):
        for j in range(m + 1):
            for di, dj in moves:
                if i < di or j < dj:
                    continue
                like = 0.0
                if di and dj:
                    like = _like("".join(x[0] for x in a[i - di:i]), "".join(x[0] for x in b[j - dj:j]))
                    if di + dj > 2 and like < 0.92:
                        continue
                c = cost[i - di, j - dj][0] + (1.6 * (1 - like) if di and dj else 1.0)
                if (i, j) not in cost or c < cost[i, j][0] - 1e-9:
                    cost[i, j] = (c, (di, dj), like)
    bad, missing, i, j = set(), [], n, m
    while i or j:
        _, (di, dj), like = cost[i, j]
        if not dj:
            missing.append(a[i - 1][1])
        elif not di or like < 0.7:
            bad |= set(range(j - dj, j))
        i, j = i - di, j - dj
    glued = _like("".join(x[0] for x in a), "".join(x[0] for x in b))
    ok = glued == 1.0 or (not bad and not missing)
    shown = []
    for k, (_, raw) in enumerate(b):  # одно «20» могло дать два слова
        if shown and k and b[k - 1][1] is raw:
            shown[-1][1] = shown[-1][1] or (k in bad)
        else:
            shown.append([raw, k in bad])
    if ok:
        shown, missing = [[w, False] for w, _ in shown], []
    return {"score": round(max(0.0, 1 - cost[n, m][0] / max(n, m)), 3), "ok": ok, "heard": shown, "missing": missing[::-1]}


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n)
    return many if 10 < n % 100 < 20 else one if n % 10 == 1 else few if 1 < n % 10 < 5 else many
