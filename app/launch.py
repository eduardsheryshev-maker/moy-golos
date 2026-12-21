"""Двойной щелчок: поднимает программу, если она не запущена, и открывает её окно."""
import sys
import traceback

import client
import platform_tools


def main():
    try:
        url = client.ensure()
        platform_tools.open_window(url, client.DATA / "okno")
    except client.Refused as e:
        platform_tools.alert("Мой голос", str(e))
        return 1
    except Exception as e:  # noqa: BLE001 — без консоли человек иначе ничего не увидит
        (client.DATA / "logs").mkdir(parents=True, exist_ok=True)
        (client.DATA / "logs" / "launch.log").write_text(traceback.format_exc(), encoding="utf-8")
        platform_tools.alert("Мой голос", f"Программа не открылась: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
