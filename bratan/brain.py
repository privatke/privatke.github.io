"""Bratan's brain: OpenCode through the local bridge, with a rule fallback."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import sys
import time
import urllib.request
from collections import deque
from pathlib import Path

from .config import Config
from .persona import (
    FEED_REFUSAL,
    PERSONA,
    is_feed_refusal,
    refusal_line,
    rules_reply,
    sanitize_reply,
    state_prompt,
    tone_line,
)

log = logging.getLogger("bratan.brain")
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

FEEDING_RE = re.compile(
    r"корм|кормил|кормит|покорми|кормилец|жрат|жрать|\bед[аыу]\b|голод|сыт|feed",
    re.I,
)


def _food_topic(text: str) -> bool:
    return bool(FEEDING_RE.search(text or ""))


def _strip_feeding(text: str) -> str:
    parts = re.split(r"(?<=[.!?…])\s+", text or "")
    kept = [part for part in parts if part and not FEEDING_RE.search(part)]
    return " ".join(kept).strip()


class OpenCodeClient:
    """A small, timeout-aware client for OpenCode's one-shot text endpoint.

    It reuses the service address/password helpers from capri-opencode-bridge,
    but not its Capri-specific prompt note: Bratan has his own persona.
    """

    def __init__(self, bridge_dir: Path):
        self.bridge_dir = Path(bridge_dir)
        self.bridge = None
        self.cfg = None
        self.retry_after = 0.0
        self._load()

    def _load(self):
        if not (self.bridge_dir / "capri_opencode_bridge.py").exists():
            log.warning("bridge not found at %s; using rules", self.bridge_dir)
            return
        sys.path.insert(0, str(self.bridge_dir))
        try:
            import capri_opencode_bridge as bridge  # type: ignore
        except Exception as error:  # noqa: BLE001
            log.warning("bridge import failed: %s; using rules", error)
            return
        try:
            self.cfg = bridge.load_config()
        except Exception as error:  # noqa: BLE001
            log.warning("bridge config failed: %s; using rules", error)
            return
        self.bridge = bridge
        log.info("OpenCode brain ready: %s/%s", self.cfg.get("provider"), self.cfg.get("model"))

    @property
    def ready(self) -> bool:
        return self.bridge is not None and self.cfg is not None

    def generate(self, prompt: str) -> str:
        if not self.ready:
            raise RuntimeError("bridge is not ready")
        if time.time() < self.retry_after:
            raise RuntimeError("bridge cooldown")
        bridge = self.bridge
        cfg = self.cfg
        try:
            base = bridge.service_url(cfg)
            password = bridge.service_password(cfg)
            payload = json.dumps(
                {
                    "prompt": prompt,
                    "model": {"providerID": cfg["provider"], "id": cfg["model"]},
                },
                ensure_ascii=False,
            ).encode("utf-8")
            basic = base64.b64encode(("opencode:" + password).encode("utf-8")).decode("ascii")
            request = urllib.request.Request(
                base + "/api/experimental/generate/text",
                data=payload,
                method="POST",
                headers={
                    "Content-Type": "application/json; charset=utf-8",
                    "Authorization": "Basic " + basic,
                },
            )
            with _opener.open(request, timeout=25) as response:
                raw = response.read()
            data = json.loads(raw.decode("utf-8"))
            text = (data.get("data") or {}).get("text")
            if not isinstance(text, str) or not text.strip():
                raise RuntimeError("empty answer")
            return text.strip()
        except Exception:
            self.retry_after = time.time() + 90
            raise


class Brain:
    def __init__(self, config: Config):
        self.config = config
        self.client = OpenCodeClient(config.bridge_dir) if config.brain == "opencode" else None
        self.recent: deque[str] = deque(maxlen=12)

    def build_prompt(self, state, history) -> str:
        lines = [
            PERSONA,
            "",
            "СОСТОЯНИЕ:",
            state_prompt(state),
            "",
            "ЧАТ:",
        ]
        for name, text, is_bot in history[-10:]:
            speaker = "БРАТАН" if is_bot else (name or "гой")
            lines.append(f"{speaker}: {text[:300]}")
        lines.extend(
            [
                "",
                "Ответь на последнее сообщение. Одно или два предложения, максимум 25 слов. "
                "Без эмодзи, без списков, без кавычек, без обращения к себе в третьем лице. "
                "Не повторяй чужие фразы и не пересказывай сообщение.",
                "ASSISTANT:",
            ]
        )
        return "\n".join(lines)[-8000:]

    async def reply(self, state, history) -> str:
        started = time.time()
        last = history[-1][1] if history else ""
        if is_feed_refusal(last):
            return refusal_line(state)

        if self.client and self.client.ready:
            prompt = self.build_prompt(state, history)
            try:
                raw = await asyncio.wait_for(
                    asyncio.to_thread(self.client.generate, prompt), timeout=28
                )
                answer = sanitize_reply(raw, self.config.max_reply_chars)
                if answer and not _food_topic(last):
                    answer = _strip_feeding(answer)
                    if not answer:
                        answer = rules_reply(last, state, list(self.recent))
                        answer = _strip_feeding(answer)
                    if not answer:
                        answer = tone_line(state)
                if answer:
                    log.info(
                        "opencode reply: prompt=%s chars answer=%s chars in %.1fs",
                        len(prompt), len(answer), time.time() - started,
                    )
                    return answer
                log.info("opencode answer had no Russian; using rules")
            except Exception as error:  # noqa: BLE001
                log.warning("opencode failed (%s); using rules", type(error).__name__)
                if self.client:
                    self.client.retry_after = time.time() + 90

        last = history[-1][1] if history else ""
        answer = rules_reply(last, state, list(self.recent))
        if not _food_topic(last):
            answer = _strip_feeding(answer) or tone_line(state)
        self.recent.append(answer)
        return answer
