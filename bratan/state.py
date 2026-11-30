"""SQLite state for the shared pet: hunger, mood, levels, feed cooldowns."""

from __future__ import annotations

import secrets
import sqlite3
import time
from dataclasses import dataclass, fields
from pathlib import Path

from .levels import level_info

FEED_COOLDOWN = 15 * 60
PET_COOLDOWN = 5 * 60
PLAY_COOLDOWN = 10 * 60
DEATH_AFTER = 36 * 3600


@dataclass
class ChatState:
    chat_id: int
    title: str = ""
    is_group: bool = True
    hunger: float = 55.0
    mood: float = 65.0
    energy: float = 70.0
    xp: int = 0
    level: int = 1
    dead: bool = False
    dead_since: float = 0.0
    last_tick: float = 0.0
    last_fed: float = 0.0
    last_status: float = 0.0
    last_activity: float = 0.0
    last_reply: float = 0.0
    fed_total: int = 0


@dataclass
class UserState:
    chat_id: int
    user_id: int
    name: str = ""
    fed: int = 0
    petted: int = 0
    played: int = 0
    last_fed: float = 0.0
    last_pet: float = 0.0
    last_play: float = 0.0


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


class PetStore:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(str(path), timeout=15, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self._create()

    def _create(self):
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS chats (
                chat_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '',
                is_group INTEGER NOT NULL DEFAULT 1,
                hunger REAL NOT NULL DEFAULT 55,
                mood REAL NOT NULL DEFAULT 65,
                energy REAL NOT NULL DEFAULT 70,
                xp INTEGER NOT NULL DEFAULT 0,
                level INTEGER NOT NULL DEFAULT 1,
                dead INTEGER NOT NULL DEFAULT 0,
                dead_since REAL NOT NULL DEFAULT 0,
                last_tick REAL NOT NULL DEFAULT 0,
                last_fed REAL NOT NULL DEFAULT 0,
                last_status REAL NOT NULL DEFAULT 0,
                last_activity REAL NOT NULL DEFAULT 0,
                last_reply REAL NOT NULL DEFAULT 0,
                fed_total INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS webapp_sessions (
                session_id TEXT PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created REAL NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS users (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                fed INTEGER NOT NULL DEFAULT 0,
                petted INTEGER NOT NULL DEFAULT 0,
                played INTEGER NOT NULL DEFAULT 0,
                last_fed REAL NOT NULL DEFAULT 0,
                last_pet REAL NOT NULL DEFAULT 0,
                last_play REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (chat_id, user_id)
            );
            """
        )

    def close(self):
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    # ---------- chats ----------

    def _row_to_state(self, row: sqlite3.Row) -> ChatState:
        data = {key: row[key] for key in row.keys()}
        data["is_group"] = bool(data.get("is_group", 1))
        data["dead"] = bool(data.get("dead", 0))
        return ChatState(**{f.name: data[f.name] for f in fields(ChatState) if f.name in data})

    def get(self, chat_id: int, title: str = "", is_group: bool = True, now: float | None = None) -> ChatState:
        now = time.time() if now is None else now
        row = self.conn.execute("SELECT * FROM chats WHERE chat_id = ?", (chat_id,)).fetchone()
        if row is None:
            self.conn.execute(
                "INSERT INTO chats (chat_id, title, is_group, last_tick, last_fed) VALUES (?, ?, ?, ?, ?)",
                (chat_id, title[:120], 1 if is_group else 0, now, now),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM chats WHERE chat_id = ?", (chat_id,)).fetchone()
        state = self._row_to_state(row)
        if title and title != state.title:
            state.title = title[:120]
        self._advance(state, now)
        self._save(state)
        return state

    def _advance(self, state: ChatState, now: float) -> bool:
        if not state.last_tick:
            state.last_tick = now
            state.last_fed = state.last_fed or now
            return False
        hours = max(0.0, (now - state.last_tick) / 3600.0)
        if hours <= 0:
            return False
        state.hunger = _clamp(state.hunger - 1.3 * hours)
        mood_rate = 0.25 + (0.45 if state.hunger < 30 else 0.0)
        state.mood = _clamp(state.mood - mood_rate * hours)
        state.energy = _clamp(state.energy + 0.8 * hours)
        state.last_tick = now
        if (
            state.hunger <= 0
            and not state.dead
            and now - (state.last_fed or now) > DEATH_AFTER
        ):
            state.dead = True
            state.dead_since = now
            state.mood = 5.0
        old_level = state.level
        _, _, _, _ = level_info(state.xp)
        state.level = level_info(state.xp)[0]
        return state.level > old_level

    def _save(self, state: ChatState):
        self.conn.execute(
            """
            UPDATE chats SET title=?, is_group=?, hunger=?, mood=?, energy=?, xp=?, level=?,
                dead=?, dead_since=?, last_tick=?, last_fed=?, last_status=?, last_activity=?,
                last_reply=?, fed_total=?
            WHERE chat_id=?
            """,
            (
                state.title,
                1 if state.is_group else 0,
                state.hunger,
                state.mood,
                state.energy,
                state.xp,
                state.level,
                1 if state.dead else 0,
                state.dead_since,
                state.last_tick,
                state.last_fed,
                state.last_status,
                state.last_activity,
                state.last_reply,
                state.fed_total,
                state.chat_id,
            ),
        )
        self.conn.commit()

    def on_message(self, state: ChatState, now: float | None = None) -> bool:
        """Small passive feed and XP for chat activity. Returns level-up."""
        now = time.time() if now is None else now
        old_level = level_info(state.xp)[0]
        if now - (state.last_activity or 0) > 4:
            state.xp += 1
        state.hunger = _clamp(state.hunger + 0.05)
        state.last_activity = now
        state.level = level_info(state.xp)[0]
        self._save(state)
        return state.level > old_level

    def spend(self, state: ChatState, hunger: float, energy: float) -> tuple[bool, str]:
        if state.dead:
            return False, "я на дне, братан. сначала /revive"
        if state.energy < energy:
            return False, f"мало энергии, братан. надо {energy:.0f}, а у меня {state.energy:.0f}"
        if state.hunger < hunger:
            return False, f"я слишком голоден для этого. надо {hunger:.0f} сытости, а у меня {state.hunger:.0f}"
        state.hunger = _clamp(state.hunger - hunger)
        state.energy = _clamp(state.energy - energy)
        self._save(state)
        return True, ""

    def add_mood(self, state: ChatState, amount: float):
        state.mood = _clamp(state.mood + amount)
        self._save(state)

    def apply_game(self, state: ChatState, hunger: float, energy: float, mood: float) -> dict:
        before_hunger, before_energy, before_mood = state.hunger, state.energy, state.mood
        state.hunger = _clamp(state.hunger - hunger)
        state.energy = _clamp(state.energy - energy)
        state.mood = _clamp(state.mood + mood)
        self._save(state)
        return {
            "hunger": round(before_hunger - state.hunger),
            "energy": round(before_energy - state.energy),
            "mood": round(state.mood - before_mood),
        }

    def create_webapp_session(self, chat_id: int, user_id: int) -> str:
        now = time.time()
        self.conn.execute("DELETE FROM webapp_sessions WHERE created < ?", (now - 7 * 86400,))
        session_id = secrets.token_hex(5)
        while self.conn.execute(
            "SELECT 1 FROM webapp_sessions WHERE session_id=?", (session_id,)
        ).fetchone():
            session_id = secrets.token_hex(5)
        self.conn.execute(
            "INSERT INTO webapp_sessions (session_id, chat_id, user_id, created) VALUES (?, ?, ?, ?)",
            (session_id, chat_id, user_id, now),
        )
        self.conn.commit()
        return session_id

    def get_webapp_session(self, session_id: str, user_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT * FROM webapp_sessions WHERE session_id=?", (session_id,)
        ).fetchone()
        if row is None:
            return None
        if row["used"] or row["user_id"] != user_id or time.time() - row["created"] > 4 * 3600:
            return None
        return int(row["chat_id"])

    def claim_webapp_session(self, session_id: str, user_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT * FROM webapp_sessions WHERE session_id=?", (session_id,)
        ).fetchone()
        if row is None:
            return None
        if row["used"] or row["user_id"] != user_id or time.time() - row["created"] > 4 * 3600:
            return None
        self.conn.execute(
            "UPDATE webapp_sessions SET used=1 WHERE session_id=?", (session_id,)
        )
        self.conn.commit()
        return int(row["chat_id"])

    def add_xp(self, state: ChatState, amount: int) -> bool:
        old_level = level_info(state.xp)[0]
        state.xp += max(0, amount)
        state.level = level_info(state.xp)[0]
        self._save(state)
        return state.level > old_level

    def set_last_reply(self, state: ChatState, now: float | None = None):
        state.last_reply = time.time() if now is None else now
        self._save(state)

    def set_last_status(self, state: ChatState, now: float | None = None):
        state.last_status = time.time() if now is None else now
        self._save(state)

    def active_chats(self, hours: int = 72, now: float | None = None):
        now = time.time() if now is None else now
        rows = self.conn.execute(
            "SELECT * FROM chats WHERE is_group=1 AND last_activity >= ? ORDER BY last_activity DESC",
            (now - hours * 3600,),
        ).fetchall()
        return [self._row_to_state(row) for row in rows]

    # ---------- users ----------

    def get_user(self, chat_id: int, user_id: int) -> UserState | None:
        row = self.conn.execute(
            "SELECT * FROM users WHERE chat_id=? AND user_id=?", (chat_id, user_id)
        ).fetchone()
        if row is None:
            return None
        return UserState(**{f.name: row[f.name] for f in fields(UserState)})

    def _user(self, chat_id: int, user_id: int, name: str) -> UserState:
        row = self.conn.execute(
            "SELECT * FROM users WHERE chat_id=? AND user_id=?", (chat_id, user_id)
        ).fetchone()
        if row is None:
            self.conn.execute(
                "INSERT INTO users (chat_id, user_id, name) VALUES (?, ?, ?)",
                (chat_id, user_id, name[:80]),
            )
            self.conn.commit()
            row = self.conn.execute(
                "SELECT * FROM users WHERE chat_id=? AND user_id=?", (chat_id, user_id)
            ).fetchone()
        elif name and row["name"] != name:
            self.conn.execute(
                "UPDATE users SET name=? WHERE chat_id=? AND user_id=?",
                (name[:80], chat_id, user_id),
            )
            self.conn.commit()
            row = self.conn.execute(
                "SELECT * FROM users WHERE chat_id=? AND user_id=?", (chat_id, user_id)
            ).fetchone()
        return UserState(**{f.name: row[f.name] for f in fields(UserState)})

    def _save_user(self, user: UserState):
        self.conn.execute(
            """
            UPDATE users SET name=?, fed=?, petted=?, played=?, last_fed=?, last_pet=?, last_play=?
            WHERE chat_id=? AND user_id=?
            """,
            (
                user.name,
                user.fed,
                user.petted,
                user.played,
                user.last_fed,
                user.last_pet,
                user.last_play,
                user.chat_id,
                user.user_id,
            ),
        )
        self.conn.commit()

    def feed(self, state: ChatState, user_id: int, name: str, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        user = self._user(state.chat_id, user_id, name)
        if state.dead:
            return {"ok": False, "reason": "я на дне, братан. сначала /revive."}
        wait = FEED_COOLDOWN - (now - user.last_fed)
        if user.last_fed and wait > 0:
            return {"ok": False, "reason": f"не так часто, братан. ещё {int(wait // 60) + 1} мин."}

        if state.hunger >= 92:
            gain, xp = 3, 3
        else:
            gain, xp = 18, 10
        state.hunger = _clamp(state.hunger + gain)
        state.mood = _clamp(state.mood + 4)
        state.energy = _clamp(state.energy + 25)
        state.fed_total += 1
        state.last_fed = now
        user.fed += 1
        user.last_fed = now
        self._save_user(user)
        level_up = self.add_xp(state, xp)
        self._save(state)
        return {
            "ok": True,
            "gain": gain,
            "hunger": state.hunger,
            "energy": state.energy,
            "level_up": level_up,
            "level": level_info(state.xp)[0],
            "title": level_info(state.xp)[1],
        }

    def pet(self, state: ChatState, user_id: int, name: str, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        user = self._user(state.chat_id, user_id, name)
        if state.dead:
            return {"ok": False, "reason": "я на дне, братан. сначала /revive."}
        wait = PET_COOLDOWN - (now - user.last_pet)
        if user.last_pet and wait > 0:
            return {"ok": False, "reason": f"я не железный. ещё {int(wait // 60) + 1} мин."}
        state.mood = _clamp(state.mood + 6)
        state.energy = _clamp(state.energy + 1)
        user.petted += 1
        user.last_pet = now
        self._save_user(user)
        level_up = self.add_xp(state, 3)
        self._save(state)
        return {"ok": True, "mood": state.mood, "level_up": level_up,
                "level": level_info(state.xp)[0], "title": level_info(state.xp)[1]}

    def play(self, state: ChatState, user_id: int, name: str, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        user = self._user(state.chat_id, user_id, name)
        if state.dead:
            return {"ok": False, "reason": "я на дне, братан. сначала /revive."}
        wait = PLAY_COOLDOWN - (now - user.last_play)
        if user.last_play and wait > 0:
            return {"ok": False, "reason": f"я устал. ещё {int(wait // 60) + 1} мин."}
        if state.energy < 10:
            return {"ok": False, "reason": "сил нет, братан. дай полежать."}
        state.mood = _clamp(state.mood + 8)
        state.hunger = _clamp(state.hunger - 6)
        state.energy = _clamp(state.energy - 5)
        user.played += 1
        user.last_play = now
        self._save_user(user)
        level_up = self.add_xp(state, 6)
        self._save(state)
        return {"ok": True, "mood": state.mood, "level_up": level_up,
                "level": level_info(state.xp)[0], "title": level_info(state.xp)[1]}

    def revive(self, state: ChatState, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        if not state.dead:
            return {"ok": False, "reason": "я и так жив, братан."}
        state.dead = False
        state.dead_since = 0
        state.hunger = 35
        state.mood = 55
        state.energy = 50
        state.last_fed = now
        level_up = self.add_xp(state, 15)
        self._save(state)
        return {"ok": True, "level_up": level_up, "level": level_info(state.xp)[0],
                "title": level_info(state.xp)[1]}

    def top(self, chat_id: int, limit: int = 5):
        rows = self.conn.execute(
            "SELECT name, fed FROM users WHERE chat_id=? AND fed>0 ORDER BY fed DESC, name LIMIT ?",
            (chat_id, limit),
        ).fetchall()
        return [(row["name"] or "гой", row["fed"]) for row in rows]
