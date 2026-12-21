"""Коннектор для чатов (MCP, stdio). Только стандартная библиотека: запускается сразу и ничего не ставит."""
import json
import sys

import client

WAIT = 45  # дольше чат может не дождаться ответа, дальше он спрашивает status
CHAT = {"type": "string", "description": "Имя этого чата, например «Сценаристы»"}
NAME = {"type": "string", "description": "Название ролика (проекта)"}
FOLDER = {"type": "string", "description": "Полный путь к папке ролика"}


def tool(name, title, text, props, need=(), read=False):
    return {"name": name, "title": title, "description": text, "inputSchema": {"type": "object", "properties": props, "required": list(need), "additionalProperties": False},
            "annotations": {"readOnlyHint": read, "destructiveHint": False, "openWorldHint": False}}


TOOLS = [
    tool("ozvuchit", "Озвучить текст", "Озвучить текст голосом владельца и положить звук в папку ролика: ozvuchka.wav и отдельные фразы. "
         "Числа и английские слова в тексте пиши так, как они звучат; пустая строка — длинная пауза. Если проект с этой папкой или названием уже есть, "
         "изменившиеся фразы озвучатся заново, остальные останутся. Если за 45 секунд не готово, дальше проверяй инструментом status.",
         {"text": {"type": "string", "description": "Текст для озвучки"}, "name": NAME, "folder": FOLDER, "voice": {"type": "string", "description": "Название голоса; без него берётся основной"}, "chat": CHAT}, ("text", "name", "chat")),
    tool("status", "Что с озвучкой", "Готова ли озвучка, где лежат файлы и какие фразы нужно послушать.", {"name": NAME, "folder": FOLDER}, read=True),
    tool("pereozvuchit", "Переозвучить фразу", "Озвучить одну фразу заново и собрать общий файл. Прошлая версия сохраняется.",
         {"name": NAME, "folder": FOLDER, "number": {"type": "integer", "minimum": 1, "description": "Номер фразы"}, "text": {"type": "string", "description": "Новый текст фразы, если его нужно поменять"}, "chat": CHAT}, ("number", "chat")),
    tool("golosa", "Голоса", "Список голосов для озвучки.", {}, read=True),
    tool("proekty", "Проекты", "Список озвученных роликов и их папок.", {}, read=True),
]


def run(name: str, a: dict) -> str:
    if name == "ozvuchit":
        if not str(a.get("chat", "")).strip():
            raise client.Refused("Укажи имя своего чата в поле chat.")
        r = client.call("speak", {k: a.get(k, "") for k in ("text", "name", "folder", "voice", "chat")})
        return client.report(client.wait(r["project"], WAIT))
    if name == "golosa":
        s = client.call("state")
        return "\n".join(v["name"] + (" (основной)" if v["id"] == s["settings"]["main_voice"] else "") for v in s["voices"]) or "Голосов пока нет. Их добавляет владелец в программе."
    if name == "proekty":
        return "\n".join(f"{p['name']} | {p['folder']} | фраз: {p['count']}, {'готово' if p['ready'] else 'не готово'}" for p in client.call("state")["projects"][:50]) or "Проектов пока нет."
    pid = client.find(a.get("name", ""), a.get("folder", ""))["id"]
    if name == "status":
        return client.report(client.wait(pid, WAIT))
    client.redo(pid, int(a["number"]), a.get("text", ""), str(a.get("chat", "")).strip() or "Чат")
    return client.report(client.wait(pid, WAIT))


def answer(m: dict):
    do, p = m.get("method"), m.get("params") or {}
    if do == "initialize":
        return {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                "serverInfo": {"name": "moy-golos", "title": "Мой голос", "version": "1.0"}}
    if do == "ping":
        return {}
    if do == "tools/list":
        return {"tools": TOOLS}
    if do == "tools/call":
        if p.get("name") not in {t["name"] for t in TOOLS}:
            raise LookupError(f"Нет инструмента {p.get('name')}")
        try:
            text, bad = run(p["name"], p.get("arguments") or {}), False
        except client.Refused as e:
            text, bad = str(e), True
        except (KeyError, ValueError, TypeError) as e:
            text, bad = f"Неверно заполнено поле: {e}", True
        return {"content": [{"type": "text", "text": text}], "isError": bad}
    raise LookupError(f"Метод {do} не поддерживается")


def main():
    out = sys.stdout.buffer
    for line in sys.stdin.buffer:
        if not line.strip():
            continue
        try:
            m = json.loads(line)
        except ValueError:
            r = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Не JSON"}}
        else:
            if not isinstance(m, dict) or "id" not in m:
                continue  # уведомление, отвечать не нужно
            try:
                r = {"jsonrpc": "2.0", "id": m["id"], "result": answer(m)}
            except LookupError as e:
                r = {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": str(e)}}
            except Exception as e:  # noqa: BLE001 — связь с чатом не рвём
                r = {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32603, "message": str(e)}}
        out.write(json.dumps(r, ensure_ascii=False).encode() + b"\n")
        out.flush()


if __name__ == "__main__":
    main()
