import sys, pathlib, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "app"))
import textkit as t

S = lambda x: [p["text"] for p in t.split(x)]


class Split(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(S("Меня зовут Эдуард, подписывайся на мой канал и на мой Telegram"), ["Меня зовут Эдуард, подписывайся на мой канал и на мой Telegram"])
        self.assertEqual(S("Раз. Два! Три? Четыре…"), ["Раз.", "Два!", "Три?", "Четыре…"])

    def test_not_split(self):
        for x in ("Живу на ул. Ленина в доме пять.", "Роман написал А. С. Пушкин давно.", "Это и т. д. без конца.", "Цена 3.5 доллара.", "«Что?» спросил он.", "Файл server.py готов."):
            self.assertEqual(S(x), [x])

    def test_year_end(self):
        self.assertEqual(len(S("Это было в 2015 г. Потом всё изменилось.")), 2)

    def test_paragraph_pause(self):
        r = t.split("Один. Два.\n\nТри.\nЧетыре.\n\n\n")
        self.assertEqual([p["para"] for p in r], [False, True, False, False])

    def test_markup(self):
        self.assertEqual(S("# Заголовок\n- **Пункт** один 🚀\n***\n[ссылка](https://a.ru)"), ["Заголовок", "Пункт один", "ссылка"])
        self.assertEqual(S("за́мок"), ["замок"])

    def test_empty(self):
        for x in ("", "  \n\n ", "... !!!", "🚀"):
            self.assertEqual(S(x), [])

    def test_long(self):
        x = "слово и ещё одно слово, " * 60
        r = S(x)
        self.assertTrue(all(len(p) <= t.MAX_PHRASE for p in r))
        self.assertEqual("".join(r).replace(" ", ""), x.replace(" ", ""))
        self.assertTrue(all(len(p) <= t.MAX_PHRASE for p in S("а" * 1000)))


class Compare(unittest.TestCase):
    def ok(self, a, b): self.assertTrue(t.compare(a, b)["ok"], (t.compare(a, b), a, b))
    def bad(self, a, b): self.assertFalse(t.compare(a, b)["ok"], (t.compare(a, b), a, b))

    def test_ok(self):
        self.ok("Меня зовут Эдуард, подписывайся на мой канал и на мой Telegram", "Меня зовут Эдуард. Подписывайся на мой канал и на мой телеграм.")
        self.ok("Это стоит двадцать долларов.", "Это стоит 20 долларов.")
        self.ok("Это стоит двадцать долларов.", "Это стоит 20$.")
        self.ok("Новая модель джи-пи-ти пять уже вышла", "Новая модель GPT 5 уже вышла")
        self.ok("Ещё двести тысяч", "Еще 200 000")

    def test_bad(self):
        self.bad("Интернет для этого не нужен.", "Интернет для этого нужен.")
        self.bad("Я отказался от платной озвучки.", "Я отказался от платной озвучки. Продолжение следует...")
        self.bad("Раз два три", "")
        self.bad("Вставляю текст и жму кнопку", "Вставляю текст")

    def test_details(self):
        r = t.compare("Интернет для этого не нужен", "Интернет для этого нужен")
        self.assertEqual(r["missing"], ["не"])
        r = t.compare("Один два", "Один трактор два")
        self.assertEqual([w for w, f in r["heard"] if f], ["трактор"])

    def test_number(self):
        for n, w in ((21, "двадцать один"), (2015, "две тысячи пятнадцать"), (1000000, "один миллион"), (11000, "одиннадцать тысяч")):
            self.assertEqual(t.number(n), w)


if __name__ == "__main__":
    unittest.main()
