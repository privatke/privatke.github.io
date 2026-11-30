"""Offline checks for the pet state and the rule-based voice."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from .persona import rules_reply, sanitize_reply, status_text, strip_pings
from .state import PetStore

FAILS = []


def check(name: str, condition: bool, detail: str = ""):
    if condition:
        print(f"  OK  {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def run() -> int:
    work = Path(tempfile.mkdtemp(prefix="bratan-test-"))
    store = PetStore(work / "test.sqlite3")
    now = 1000.0

    state = store.get(1, "тест", True, now)
    check("defaults", 50 < state.hunger < 60 and state.level == 1)

    fed = store.feed(state, 10, "@a", now)
    check("feed", fed["ok"] and state.hunger > 60, str(fed))
    check("feed energy", state.energy == min(100.0, 70.0 + 25.0), f"energy={state.energy:.1f}")

    early = store.feed(state, 10, "@a", now + 60)
    check("feed cooldown", not early["ok"], str(early))

    other = store.feed(state, 11, "@b", now + 60)
    check("second feeder", other["ok"], str(other))

    petted = store.pet(state, 10, "@a", now + 400)
    check("pet", petted["ok"], str(petted))

    played = store.play(state, 10, "@a", now + 1000)
    check("play", played["ok"], str(played))

    store.add_xp(state, 500)
    check("level up", state.level >= 3, f"level={state.level}")

    state = store.get(1, "тест", True, now + 80 * 3600)
    check("death by hunger", state.dead, f"hunger={state.hunger:.1f}")

    revived = store.revive(state, now + 80 * 3600)
    check("revive", revived["ok"] and not state.dead, str(revived))

    text = rules_reply("братан, как дела?", state, [])
    check("rules speak Russian", bool(re.search(r"[А-Яа-яЁё]", text)), text)

    cleaned = sanitize_reply("**Братан:** Привет, братан!")
    check("sanitize", cleaned == "привет, братан!", cleaned)
    check("no trailing period", sanitize_reply("нормально, братан") == "нормально, братан")
    check("no pings", strip_pings("привет @user, как дела") == "привет user, как дела")

    state.hunger = 100
    full = rules_reply("привет", state, [])
    state.hunger = 20
    hungry = rules_reply("привет", state, [])
    check("full is friendly", "гой" not in full.lower(), full)
    check("hungry is rude", full != hungry, f"{full} / {hungry}")

    card = status_text(state, store.top(1))
    check("status card", "БРАТАН" in card and "Сытость" in card, card[:40])

    store.close()
    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("All checks passed.")
    return 0
