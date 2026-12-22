"""Entry point: python -m bratan [--test|--brain-test|--check]."""

from __future__ import annotations

import argparse
import asyncio
import base64
import gzip
import hashlib
import logging
import os
import sys
import time
from pathlib import Path

from .config import DATA_DIR, load_config


def setup_logging():
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    try:
        data = DATA_DIR
        data.mkdir(parents=True, exist_ok=True)
        handlers.insert(0, logging.FileHandler(data / "bratan.log", encoding="utf-8"))
    except OSError:
        # Read-only code directory on some hosts: console logging still works.
        pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def describe(config) -> str:
    token = "задан" if config.token else "НЕ задан"
    bridge = config.bridge_dir / "capri_opencode_bridge.py"
    return (
        f"token: {token}\n"
        f"brain: {config.brain}\n"
        f"chat_id: {config.chat_id or 'любой'}\n"
        f"db: {config.db_path}\n"
        f"bridge: {config.bridge_dir} ({'есть' if bridge.exists() else 'нет'})\n"
        f"reply_chance: {config.reply_chance}\n"
        f"status_hours: {config.status_hours}\n"
        f"webapp: {config.webapp_url or 'выключен'}\n"
        f"nvidia: {config.nvidia_model} (ключ {'задан' if config.nvidia_api_key else 'НЕ задан'})"
    )


def seed_database(config):
    """One-shot state migration: BRATAN_SEED_DB_GZ_B64 -> db_path.

    The marker stores the payload digest, so setting a new seed value replaces
    the database again while the same seed is applied only once.
    """
    raw = os.environ.get("BRATAN_SEED_DB_GZ_B64", "").strip()
    if not raw:
        return
    target = Path(config.db_path)
    marker = target.with_name(target.name + ".seeded")
    log = logging.getLogger("bratan")
    try:
        payload = gzip.decompress(base64.b64decode(raw))
        digest = hashlib.sha256(payload).hexdigest()
        if marker.exists() and marker.read_text(encoding="utf-8").strip() == digest:
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".seed-tmp")
        tmp.write_bytes(payload)
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(target) + suffix)
            if path.exists():
                path.unlink()
        os.replace(tmp, target)
        marker.write_text(digest + "\n", encoding="utf-8")
        log.info("database seeded at %s (%s bytes)", target, len(payload))
    except Exception:  # noqa: BLE001 - never block startup on migration
        log.exception("failed to seed database")


async def brain_test():
    from .brain import Brain
    from .state import ChatState

    config = load_config(require_token=False)
    state = ChatState(chat_id=1, title="тест", last_tick=time.time(), last_fed=time.time())
    brain = Brain(config)
    answer = await brain.reply(state, [("@tester", "братан, как дела?", False)])
    print(answer)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001 - older consoles
        pass

    parser = argparse.ArgumentParser(prog="bratan", description="Братан — общий питомец чата")
    parser.add_argument("--test", action="store_true", help="проверить состояние без Telegram")
    parser.add_argument("--brain-test", action="store_true", help="проверить, как отвечает мозг")
    parser.add_argument("--check", action="store_true", help="показать настройки")
    args = parser.parse_args()

    setup_logging()

    if args.test:
        from .selftest import run
        return run()

    if args.brain_test:
        asyncio.run(brain_test())
        return 0

    if args.check:
        print(describe(load_config(require_token=False)))
        return 0

    try:
        from .bot import BratanBot
    except ImportError:
        print("Не установлен aiogram. Выполни: python -m pip install aiogram")
        return 1

    config = load_config()
    seed_database(config)
    print(describe(config))
    bot = BratanBot(config)
    try:
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        print("\nОстановлено.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
