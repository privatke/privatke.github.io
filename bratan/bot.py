"""Telegram handler for Bratan, the shared pet of the private chat."""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from collections import defaultdict, deque

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyParameters,
    WebAppInfo,
)

from .brain import Brain
from .config import Config
from .games import COSTS, NAMES, GameManager, GameView
from .levels import level_info
from .persona import (
    BOT_NAME,
    FEED_REFUSAL,
    HELP,
    is_feed_refusal,
    random_observation,
    status_text,
    strip_pings,
    tombstone_text,
)
from .state import PetStore

log = logging.getLogger("bratan.bot")

KEYWORDS = (
    "братан", "которыба", "корм", "покорми", "рыба", "плавник", "дно",
    "приватк", "булав", "хлеб", "еда", "жрат", "голод",
)
GAME_CODES = {"pong": "p", "chess": "c", "ttt": "t", "wordle": "w"}

COMMANDS = {
    "start": "start",
    "help": "help",
    "помощь": "help",
    "status": "status",
    "статус": "status",
    "братан": "status",
    "feed": "feed",
    "покормить": "feed",
    "корм": "feed",
    "pet": "pet",
    "погладить": "pet",
    "гладить": "pet",
    "play": "play",
    "играть": "play",
    "games": "play",
    "игры": "play",
    "pong": "pong",
    "пингпонг": "pong",
    "pingpong": "pong",
    "chess": "chess",
    "шахматы": "chess",
    "ttt": "ttt",
    "крестики": "ttt",
    "нолики": "ttt",
    "крестики-нолики": "ttt",
    "cities": "cities",
    "города": "cities",
    "город": "cities",
    "wordle": "wordle",
    "вордл": "wordle",
    "cancel": "cancel",
    "отмена": "cancel",
    "top": "top",
    "топ": "top",
    "revive": "revive",
    "воскресить": "revive",
}

INTRO = (
    f"о, привет. я {BOT_NAME}, живу в приваткЕ. ты случайно не с едой? 🐟\n\n"
)


class BratanBot:
    def __init__(self, config: Config):
        self.config = config
        self.store = PetStore(config.db_path)
        self.brain = Brain(config)
        self.bot = Bot(token=config.token, default=DefaultBotProperties(parse_mode=None))
        self.dp = Dispatcher()
        self.router = Router()
        self.router.message.register(self.on_message)
        self.router.callback_query.register(self.on_callback)
        self.dp.include_router(self.router)
        self.dp.startup.register(self.on_startup)
        self.dp.shutdown.register(self.on_shutdown)
        self.username: str | None = None
        self.history = defaultdict(lambda: deque(maxlen=config.history_size))
        self.locks = defaultdict(asyncio.Lock)
        self.game_locks = defaultdict(asyncio.Lock)
        self.reply_times = defaultdict(deque)
        self.games = GameManager(self.store)
        self.status_task: asyncio.Task | None = None

    # ---------- lifecycle ----------

    async def on_startup(self):
        me = await self.bot.get_me()
        self.username = me.username
        await self.bot.set_my_commands([
            BotCommand(command="status", description="как дела у Братана"),
            BotCommand(command="feed", description="покормить Братана"),
            BotCommand(command="pet", description="погладить Братана"),
            BotCommand(command="play", description="анимированные игры"),
            BotCommand(command="pong", description="пингпонг"),
            BotCommand(command="chess", description="шахматы"),
            BotCommand(command="ttt", description="крестики-нолики"),
            BotCommand(command="cities", description="города (текст)"),
            BotCommand(command="wordle", description="wordle (веб)"),
            BotCommand(command="top", description="кто кормит больше всех"),
            BotCommand(command="revive", description="воскресить Братана"),
            BotCommand(command="help", description="что я умею"),
        ])
        self.status_task = asyncio.create_task(self.status_loop())
        log.info("Bratan @%s is up", self.username)

    async def on_shutdown(self):
        if self.status_task:
            self.status_task.cancel()
            try:
                await self.status_task
            except asyncio.CancelledError:
                pass
        await self.bot.session.close()
        self.store.close()
        log.info("Bratan is down")

    async def run(self):
        await self.bot.delete_webhook(drop_pending_updates=True)
        await self.dp.start_polling(self.bot)

    # ---------- helpers ----------

    def _allowed(self, message: Message) -> bool:
        if self.config.chat_id is None:
            return True
        return message.chat.id == self.config.chat_id

    @staticmethod
    def _display_name(message: Message) -> str:
        user = message.from_user
        if user is None:
            return "гой"
        if user.username:
            return user.username
        return (user.first_name or "гой")[:40]

    def _clean_text(self, raw: str) -> str:
        text = raw or ""
        if self.username:
            text = re.sub(rf"@{re.escape(self.username)}\b", " ", text, flags=re.I)
        text = re.sub(r"\s+", " ", text).strip()
        return text or raw.strip()

    async def _answer(self, message: Message, text: str):
        text = strip_pings(text)
        try:
            await message.answer(
                text,
                reply_parameters=ReplyParameters(message_id=message.message_id),
            )
        except Exception:  # noqa: BLE001 - the replied message may be gone
            await message.answer(text)

    def _start_payload(self, text: str) -> str:
        parts = (text or "").split(maxsplit=1)
        return parts[1].strip() if len(parts) > 1 else ""

    def _webapp_url(self, session: str, game: str | None = None) -> str:
        base = self.config.webapp_url.rstrip("/") + "/"
        url = f"{base}?s={session}&b={self.username}"
        if game:
            url += f"&g={game}"
        return url

    def _native_button(self, chat_id: int, user_id: int, game: str | None, text: str):
        if not self.config.webapp_url or not self.username:
            return None
        session = self.store.create_webapp_session(chat_id, user_id)
        payload = f"games_{session}"
        if game:
            payload += GAME_CODES[game]
        return InlineKeyboardButton(
            text=text, url=f"https://t.me/{self.username}?start={payload}"
        )

    async def _send_native_keyboard(self, message: Message, session: str, game: str | None):
        url = self._webapp_url(session, game)
        keyboard = ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="🎮 играть", web_app=WebAppInfo(url=url))]],
            resize_keyboard=True,
            one_time_keyboard=True,
        )
        await message.answer(
            "нативная Mini App. награда засчитается сама, когда игра закончится.",
            reply_markup=keyboard,
        )

    async def _open_native_games(self, message: Message, payload: str):
        data = payload[6:] if payload.startswith("games_") else ""
        if len(data) not in (10, 11):
            await message.answer("сессия протухла. открой игру заново")
            return
        session = data[:10]
        game = {"p": "pong", "c": "chess", "t": "ttt", "w": "wordle"}.get(data[10:])
        chat_id = self.store.get_webapp_session(session, message.from_user.id)
        if chat_id is None:
            await message.answer("сессия протухла. открой игру заново")
            return
        await self._send_native_keyboard(message, session, game)

    async def _is_group_member(self, user_id: int) -> bool:
        if not self.config.chat_id:
            return True
        try:
            member = await self.bot.get_chat_member(self.config.chat_id, user_id)
        except Exception:  # noqa: BLE001 - user left or bot lost access
            return False
        status = str(getattr(member, "status", ""))
        if status == "restricted":
            return bool(getattr(member, "is_member", False))
        return status in ("creator", "administrator", "member")

    async def _handle_dm_game(self, message: Message, command: str):
        if not await self._is_group_member(message.from_user.id):
            await message.answer("игры доступны участникам приватки")
            return
        game = None if command == "play" else command
        chat_id = self.config.chat_id or message.chat.id
        session = self.store.create_webapp_session(chat_id, message.from_user.id)
        await self._send_native_keyboard(message, session, game)

    async def _handle_webapp_data(self, message: Message):
        try:
            data = json.loads(message.web_app_data.data)
        except (TypeError, ValueError):
            await message.answer("не понял результат игры")
            return
        session = str(data.get("s") or "")
        game = data.get("game")
        result = data.get("result")
        if game not in COSTS or result not in ("win", "lose", "draw"):
            await message.answer("не понял результат игры")
            return
        chat_id = self.store.claim_webapp_session(session, message.from_user.id)
        if chat_id is None:
            await message.answer("сессия протухла или уже использована. открой игру заново")
            return
        state = self.store.get(chat_id, "", True)
        actual = self.store.apply_game(state, *COSTS[game])
        label = {"win": "победа", "lose": "поражение", "draw": "ничья"}[result]
        await message.answer(strip_pings(
            f"🎮 {NAMES[game]}: {label}\n"
            f"−{actual['hunger']} сытости · −{actual['energy']} энергии · "
            f"+{actual['mood']} настроения"
        ))

    async def _handle_claim(self, message: Message, payload: str):
        data = payload[2:] if payload.startswith("g=") else ""
        if len(data) != 12:
            await message.answer("не понял награду. открой игру заново")
            return
        session, game_code, result_code = data[:10], data[10], data[11]
        game = {"p": "pong", "c": "chess", "t": "ttt", "w": "wordle"}.get(game_code)
        result = {"w": "win", "l": "lose", "d": "draw"}.get(result_code)
        if not game or not result:
            await message.answer("не понял награду. открой игру заново")
            return
        chat_id = self.store.claim_webapp_session(session, message.from_user.id)
        if chat_id is None:
            await message.answer("сессия протухла или уже использована. открой игру заново")
            return
        state = self.store.get(chat_id, "", True)
        actual = self.store.apply_game(state, *COSTS[game])
        label = {"win": "победа", "lose": "поражение", "draw": "ничья"}[result]
        text = f"🎮 {NAMES[game]}: {label}"
        text += (
            f"\n−{actual['hunger']} сытости · −{actual['energy']} энергии · "
            f"+{actual['mood']} настроения"
        )
        await message.answer(strip_pings(text))

    async def _send_game(self, message: Message, view: GameView):
        if not view.ok:
            await self._answer(message, view.reason or "не получилось")
            return
        await message.answer(
            strip_pings(view.text), reply_markup=view.keyboard, parse_mode="HTML"
        )

    async def _typing(self, chat_id: int):
        while True:
            try:
                await self.bot.send_chat_action(chat_id, ChatAction.TYPING)
            except Exception:  # noqa: BLE001 - a failed action must not kill the answer
                return
            await asyncio.sleep(4)

    def _command(self, text: str) -> str | None:
        if not text.startswith("/"):
            return None
        token = text.split(maxsplit=1)[0][1:]
        name, _, mention = token.partition("@")
        if mention and self.username and mention.lower() != self.username.lower():
            return None
        return COMMANDS.get(name.lower())

    def _remember(self, chat_id: int, name: str, text: str, is_bot: bool = False):
        clean = re.sub(r"\s+", " ", text or "").strip()
        if clean:
            self.history[chat_id].append((name, clean[:300], is_bot))

    def _budget_ok(self, chat_id: int, now: float) -> bool:
        """At most 8 unprompted replies per 10 minutes in one chat."""
        times = self.reply_times[chat_id]
        while times and now - times[0] > 600:
            times.popleft()
        return len(times) < 8

    # ---------- incoming messages ----------

    async def on_message(self, message: Message):
        try:
            await self._on_message(message)
        except Exception:  # noqa: BLE001 - one bad message must not stop polling
            log.exception("message handling failed in chat %s", message.chat.id)

    async def _on_message(self, message: Message):
        if message.chat.type == "channel":
            return
        if message.from_user is None or message.from_user.is_bot:
            return
        if message.web_app_data:
            await self._handle_webapp_data(message)
            return
        text = message.text or message.caption
        if not text:
            return
        raw = text.strip()
        if raw.startswith("/start"):
            payload = self._start_payload(raw)
            if payload.startswith("games_") and message.chat.type == "private":
                await self._open_native_games(message, payload)
                return
            if payload.startswith("g=") and (
                message.chat.type == "private" or self._allowed(message)
            ):
                await self._handle_claim(message, payload)
                return
        if message.chat.type == "private" and raw.startswith("/"):
            command = self._command(raw)
            if command in ("play", "pong", "chess", "ttt", "wordle"):
                await self._handle_dm_game(message, command)
                return
        if not self._allowed(message):
            if message.chat.type == "private":
                await self._answer(message, "я живу в приватке. добавь меня туда, братан")
            return

        now = time.time()
        raw = text.strip()
        state = self.store.get(
            message.chat.id,
            message.chat.title or message.chat.full_name or "",
            message.chat.type in ("group", "supergroup"),
            now,
        )

        command = self._command(raw)
        if command:
            await self._handle_command(message, state, command, now)
            return

        name = self._display_name(message)
        clean = self._clean_text(raw)
        chess_view = self.games.chess_move(message.chat.id, message.from_user.id, clean)
        if chess_view is not None:
            await self._send_game(message, chess_view)
            return
        cities_view = self.games.cities_move(message.chat.id, message.from_user.id, clean)
        if cities_view is not None:
            await self._send_game(message, cities_view)
            return
        level_up = self.store.on_message(state, now)
        self._remember(message.chat.id, name, clean)

        low = clean.lower()
        mentioned = bool(self.username and f"@{self.username.lower()}" in raw.lower())
        reply_to_bot = bool(
            message.reply_to_message
            and message.reply_to_message.from_user
            and message.reply_to_message.from_user.id == self.bot.id
        )
        refusal = is_feed_refusal(clean)
        keyword = any(word in low for word in KEYWORDS)
        if keyword and not (mentioned or reply_to_bot):
            keyword = random.random() < 0.35
        triggered = (
            mentioned
            or reply_to_bot
            or refusal
            or keyword
            or random.random() < self.config.reply_chance
        )

        if state.dead:
            if refusal and now - (state.last_reply or 0) > 30:
                await self._answer(message, FEED_REFUSAL)
                self.store.set_last_reply(state, now)
            elif triggered and now - (state.last_reply or 0) > 30:
                await self._answer(message, "я на дне, братан. скажи /revive, и я вернусь.")
                self.store.set_last_reply(state, now)
            return

        if not triggered or len(clean) < 2:
            return
        if now - (state.last_reply or 0) < self.config.min_reply_gap:
            return
        if not self._budget_ok(message.chat.id, now):
            return

        lock = self.locks[message.chat.id]
        if lock.locked():
            return
        async with lock:
            state = self.store.get(
                message.chat.id,
                message.chat.title or message.chat.full_name or "",
                message.chat.type in ("group", "supergroup"),
                time.time(),
            )
            if time.time() - (state.last_reply or 0) < self.config.min_reply_gap:
                return

            history = list(self.history[message.chat.id])
            typing = asyncio.create_task(self._typing(message.chat.id))
            try:
                answer = await self.brain.reply(state, history)
            finally:
                typing.cancel()
                try:
                    await typing
                except asyncio.CancelledError:
                    pass

            if not answer:
                return
            await self._answer(message, answer)
            now = time.time()
            self.store.set_last_reply(state, now)
            self.reply_times[message.chat.id].append(now)
            self._remember(message.chat.id, BOT_NAME, answer, True)

            if level_up:
                level, title, _, _ = level_info(state.xp)
                await self._answer(message, f"новый уровень: {level} — {title}. растём, братан")

    async def on_callback(self, callback: CallbackQuery):
        try:
            await self._on_callback(callback)
        except Exception:  # noqa: BLE001 - one broken button must not stop the bot
            log.exception("callback failed")
            try:
                await callback.answer("что-то сломалось, попробуй ещё", show_alert=True)
            except Exception:  # noqa: BLE001
                pass

    async def _on_callback(self, callback: CallbackQuery):
        message = callback.message
        if message is None:
            await callback.answer()
            return
        chat = message.chat
        data = callback.data or ""
        async with self.game_locks[chat.id]:
            if data.startswith("menu:"):
                kind = data.split(":", 1)[1]
                state = self.store.get(
                    chat.id,
                    chat.title or chat.full_name or "",
                    chat.type in ("group", "supergroup"),
                )
                view = self.games.start(kind, chat.id, callback.from_user.id, state)
                if not view.ok:
                    await callback.answer(view.reason or "не получилось", show_alert=True)
                    return
                await callback.answer()
                text = strip_pings(view.text)
                try:
                    await message.edit_text(text, reply_markup=view.keyboard, parse_mode="HTML")
                except Exception:  # noqa: BLE001
                    await message.answer(text, reply_markup=view.keyboard, parse_mode="HTML")
                return

            view = self.games.callback(data, callback.from_user.id)
            if view is None:
                await callback.answer()
                return
            if not view.ok:
                await callback.answer(view.reason or "не получилось", show_alert=True)
                return
            await callback.answer()
            text = strip_pings(view.text)
            try:
                await message.edit_text(text, reply_markup=view.keyboard, parse_mode="HTML")
            except Exception:  # noqa: BLE001
                try:
                    await message.answer(text, reply_markup=view.keyboard, parse_mode="HTML")
                except Exception:  # noqa: BLE001
                    log.exception("game edit failed")

    # ---------- commands ----------

    async def _handle_command(self, message: Message, state, command: str, now: float):
        chat_id = message.chat.id
        name = self._display_name(message)
        user_id = message.from_user.id
        self.store.on_message(state, now)

        if command == "start":
            await self._answer(message, INTRO + HELP)
            return
        if command == "help":
            await self._answer(message, HELP)
            return
        if command == "status":
            text = status_text(state, self.store.top(chat_id))
            await self._answer(message, text)
            self.store.set_last_status(state, now)
            return
        if command == "feed":
            result = self.store.feed(state, user_id, name, now)
            if result["ok"]:
                text = f"о, корм. ты лучший, братан. сытость {result['hunger']:.0f}/100 · энергия {result['energy']:.0f}/100"
                if result["gain"] < 10:
                    text += " я и так как шар, но приятно"
                if result["level_up"]:
                    text += f"\n\nновый уровень: {result['level']} — {result['title']}. база"
                await self._answer(message, text)
            else:
                await self._answer(message, result["reason"])
            return
        if command == "pet":
            result = self.store.pet(state, user_id, name, now)
            if result["ok"]:
                text = "чешуя довольна. ещё бы корма"
                if result["level_up"]:
                    text += f"\n\nновый уровень: {result['level']} — {result['title']}. база"
                await self._answer(message, text)
            else:
                await self._answer(message, result["reason"])
            return
        if command == "play":
            button = self._native_button(chat_id, user_id, None, "🎮 открыть игры")
            if button:
                keyboard = InlineKeyboardMarkup(inline_keyboard=[
                    [button],
                    [InlineKeyboardButton(text="🏓 текстовый пингпонг", callback_data="menu:pong")],
                    [InlineKeyboardButton(text="♟ текстовые шахматы", callback_data="menu:chess")],
                    [InlineKeyboardButton(text="🐟 текстовые крестики", callback_data="menu:ttt")],
                    [InlineKeyboardButton(text="🏙 текстовые города", callback_data="menu:cities")],
                ])
                await message.answer(
                    "нативная Mini App откроется в личке с ботом. нажми Start, потом «🎮 играть». награда засчитается сама.",
                    reply_markup=keyboard,
                )
            else:
                text, keyboard = GameManager.menu()
                await message.answer(text, reply_markup=keyboard)
            return
        if command in ("pong", "chess", "ttt", "wordle"):
            button = self._native_button(
                chat_id, user_id, command, f"🎮 открыть {NAMES[command]}"
            )
            if button:
                rows = [[button]]
                if command != "wordle":
                    rows.append([InlineKeyboardButton(
                        text="текстовая версия", callback_data=f"menu:{command}"
                    )])
                keyboard = InlineKeyboardMarkup(inline_keyboard=rows)
                await message.answer(
                    f"нативная Mini App {NAMES[command]} откроется в личке. нажми Start, потом «🎮 играть». награда сама.",
                    reply_markup=keyboard,
                )
            elif command == "wordle":
                await self._answer(message, "wordle есть только в веб-игре. включи BRATAN_WEBAPP_URL")
            else:
                view = self.games.start(command, chat_id, user_id, state)
                await self._send_game(message, view)
            return
        if command == "cities":
            view = self.games.start("cities", chat_id, user_id, state)
            await self._send_game(message, view)
            return
        if command == "cancel":
            await self._answer(message, self.games.cancel(chat_id, user_id))
            return
        if command == "top":
            top = self.store.top(chat_id, 10)
            if not top:
                text = "ещё никто не кормил. я начинаю подозревать вас, гои"
            else:
                lines = [f"{index}. {who} — {count}" for index, (who, count) in enumerate(top, 1)]
                text = "топ кормящих:\n" + "\n".join(lines)
            await self._answer(message, text)
            return
        if command == "revive":
            result = self.store.revive(state, now)
            if result["ok"]:
                text = "я вернулся с дна. не делайте так больше, братаны"
                if result["level_up"]:
                    text += f"\n\nновый уровень: {result['level']} — {result['title']}. база"
                await self._answer(message, text)
            else:
                await self._answer(message, result["reason"])
            return

    # ---------- proactive status ----------

    async def status_loop(self):
        await asyncio.sleep(60)
        while True:
            try:
                now = time.time()
                for chat in self.store.active_chats(72, now):
                    if self.config.chat_id and chat.chat_id != self.config.chat_id:
                        continue
                    state = self.store.get(chat.chat_id, chat.title, chat.is_group, now)
                    interval = (24 * 3600 if state.dead else self.config.status_hours * 3600)
                    if now - (state.last_status or 0) < interval:
                        continue
                    if state.dead:
                        text = tombstone_text()
                    else:
                        text = status_text(state, self.store.top(chat.chat_id))
                        text += "\n" + random_observation()
                    try:
                        await self.bot.send_message(chat.chat_id, strip_pings(text))
                    except Exception as error:  # noqa: BLE001 - bot may have been removed
                        log.warning("status failed for %s: %s", chat.chat_id, type(error).__name__)
                        continue
                    self.store.set_last_status(state, now)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - the loop must survive
                log.exception("status loop failed")
            await asyncio.sleep(600)
