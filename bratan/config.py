"""Configuration for the Bratan bot, read from .env or the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parent


def _data_dir() -> Path:
    override = os.environ.get("BRATAN_DATA_DIR", "").strip()
    if override:
        candidate = Path(override)
        return candidate if candidate.is_absolute() else ROOT / candidate
    # FadeHost and similar PaaS containers keep everything under /data.
    if os.name != "nt" and Path("/data").is_dir():
        return Path("/data")
    return PACKAGE / "data"


DATA_DIR = _data_dir()


def _read_env(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _path(value: str, fallback: Path) -> Path:
    if not value:
        return fallback
    candidate = Path(value)
    return candidate if candidate.is_absolute() else ROOT / candidate


@dataclass(frozen=True)
class Config:
    token: str
    chat_id: int | None
    brain: str
    bridge_dir: Path
    db_path: Path
    reply_chance: float
    status_hours: float
    min_reply_gap: float
    history_size: int
    max_reply_chars: int
    webapp_url: str
    nvidia_api_key: str
    nvidia_model: str
    nvidia_base_url: str


def load_config(require_token: bool = True) -> Config:
    _read_env(PACKAGE / ".env")
    _read_env(ROOT / ".env")

    token = (
        os.environ.get("BRATAN_BOT_TOKEN")
        or os.environ.get("TELEGRAM_BOT_TOKEN")
        or os.environ.get("BOT_TOKEN")
        or ""
    ).strip()
    if require_token and not token:
        raise SystemExit(
            "Не задан BRATAN_BOT_TOKEN.\n"
            "Создай .env рядом с папкой bratan (или внутри неё) и вставь токен:\n"
            "  BRATAN_BOT_TOKEN=123456:ABC...\n"
            "Токен выдаёт @BotFather."
        )

    raw_chat = os.environ.get("BRATAN_CHAT_ID", "").strip()
    try:
        chat_id = int(raw_chat) if raw_chat else None
    except ValueError:
        chat_id = None

    brain = os.environ.get("BRATAN_BRAIN", "opencode").strip().lower()
    if brain not in ("opencode", "nvidia", "rules"):
        brain = "opencode"

    nvidia_api_key = os.environ.get("NVIDIA_API_KEY", "").strip()
    nvidia_model = os.environ.get(
        "BRATAN_NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b"
    ).strip()
    nvidia_base_url = os.environ.get(
        "BRATAN_NVIDIA_URL", "https://integrate.api.nvidia.com/v1"
    ).strip().rstrip("/")

    try:
        reply_chance = float(os.environ.get("BRATAN_REPLY_CHANCE", "0.08"))
    except ValueError:
        reply_chance = 0.08
    reply_chance = max(0.0, min(1.0, reply_chance))

    try:
        status_hours = float(os.environ.get("BRATAN_STATUS_HOURS", "10"))
    except ValueError:
        status_hours = 10.0
    status_hours = max(1.0, status_hours)

    try:
        min_reply_gap = float(os.environ.get("BRATAN_REPLY_GAP", "4"))
    except ValueError:
        min_reply_gap = 4.0
    min_reply_gap = max(0.0, min_reply_gap)

    try:
        history_size = int(os.environ.get("BRATAN_HISTORY", "14"))
    except ValueError:
        history_size = 14
    history_size = max(4, min(40, history_size))

    try:
        max_reply_chars = int(os.environ.get("BRATAN_REPLY_CHARS", "240"))
    except ValueError:
        max_reply_chars = 240
    max_reply_chars = max(80, min(600, max_reply_chars))

    webapp_url = os.environ.get(
        "BRATAN_WEBAPP_URL", "https://privatke.github.io/webapp/"
    ).strip()

    return Config(
        token=token,
        chat_id=chat_id,
        brain=brain,
        bridge_dir=_path(os.environ.get("BRATAN_BRIDGE_DIR", ""), ROOT / "capri-opencode-bridge"),
        db_path=_path(os.environ.get("BRATAN_DB", ""), DATA_DIR / "bratan.sqlite3"),
        reply_chance=reply_chance,
        status_hours=status_hours,
        min_reply_gap=min_reply_gap,
        history_size=history_size,
        max_reply_chars=max_reply_chars,
        webapp_url=webapp_url,
        nvidia_api_key=nvidia_api_key,
        nvidia_model=nvidia_model,
        nvidia_base_url=nvidia_base_url,
    )
