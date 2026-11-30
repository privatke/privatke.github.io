"""Mini-games for Bratan: pong, chess and fish-vs-bee tic-tac-toe."""

from __future__ import annotations

import random
import re
import secrets
import time
from dataclasses import dataclass, field

import chess
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .cities import city_key, city_name, first_letter, next_letter, pick_city
from .state import ChatState, PetStore

COSTS = {
    "pong": (10.0, 15.0, 20.0),
    "chess": (15.0, 20.0, 25.0),
    "ttt": (5.0, 10.0, 15.0),
    "cities": (5.0, 10.0, 15.0),
    "wordle": (5.0, 10.0, 15.0),
}
NAMES = {
    "pong": "пингпонг",
    "chess": "шахматы",
    "ttt": "крестики-нолики",
    "cities": "города",
    "wordle": "wordle",
}
TTL = {"pong": 30 * 60, "chess": 2 * 60 * 60, "ttt": 30 * 60, "cities": 30 * 60}


@dataclass
class GameView:
    ok: bool
    text: str = ""
    keyboard: InlineKeyboardMarkup | None = None
    reason: str = ""
    finished: bool = False


@dataclass
class BaseGame:
    id: str
    chat_id: int
    user_id: int
    kind: str
    mood: float
    created: float = field(default_factory=time.time)
    finished: bool = False

    def expired(self, now: float | None = None) -> bool:
        return (now or time.time()) - self.created > TTL[self.kind]

    def render(self) -> GameView:
        raise NotImplementedError

    def callback(self, action: str, user_id: int) -> GameView:
        raise NotImplementedError


# ---------- tic-tac-toe ----------

WIN_LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8),
             (0, 3, 6), (1, 4, 7), (2, 5, 8),
             (0, 4, 8), (2, 4, 6))


class TicTacToe(BaseGame):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.board = [""] * 9
        self.result = ""

    def _win(self, mark: str) -> bool:
        return any(all(self.board[i] == mark for i in line) for line in WIN_LINES)

    def _full(self) -> bool:
        return all(self.board)

    def _best(self) -> int:
        for mark in ("bee", "fish"):
            for i in range(9):
                if not self.board[i]:
                    self.board[i] = mark
                    win = self._win(mark)
                    self.board[i] = ""
                    if win:
                        return i
        if not self.board[4]:
            return 4
        for i in (0, 2, 6, 8):
            if not self.board[i]:
                return i
        empty = [i for i in range(9) if not self.board[i]]
        return random.choice(empty)

    def _board_text(self) -> str:
        marks = {"fish": "🐟", "bee": "🐝", "": "·"}
        return "\n".join(" ".join(marks[self.board[i]] for i in range(row, row + 3))
                         for row in (0, 3, 6))

    def render(self) -> GameView:
        text = "🐟 крестики-нолики · ты 🐟 vs 🐝"
        if self.result:
            text += "\n\n" + self._board_text() + "\n\n" + self.result
            return GameView(True, text, None, finished=True)
        text += "\n\nтвой ход"
        rows = []
        marks = {"fish": "🐟", "bee": "🐝", "": "·"}
        for row in (0, 3, 6):
            rows.append([
                InlineKeyboardButton(text=marks[self.board[i]], callback_data=f"ttt:{self.id}:{i}")
                for i in range(row, row + 3)
            ])
        return GameView(True, text, InlineKeyboardMarkup(inline_keyboard=rows))

    def callback(self, action: str, user_id: int) -> GameView:
        if user_id != self.user_id:
            return GameView(False, reason="это не твоя игра")
        if self.result:
            return GameView(False, reason="игра уже закончена")
        try:
            index = int(action)
        except ValueError:
            return GameView(False, reason="не понял клетку")
        if index < 0 or index > 8 or self.board[index]:
            return GameView(False, reason="клетка занята")
        self.board[index] = "fish"
        if self._win("fish"):
            self.result = "ты выиграл, братан! 🐟"
        elif self._full():
            self.result = "ничья. неплохо"
        else:
            self.board[self._best()] = "bee"
            if self._win("bee"):
                self.result = "братан выиграл. бывает"
            elif self._full():
                self.result = "ничья. неплохо"
        return self.render()


# ---------- cities ----------

class Cities(BaseGame):
    START = "Москва"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.used: set[str] = {city_key(self.START)}
        self.last = self.START
        self.required = next_letter(self.START)
        self.result = ""
        self.mistakes = 0

    def render(self, note: str = "") -> GameView:
        text = (
            "🏙 города · ты против братана\n"
            f"последний город: {self.last}\n"
            f"тебе на: {self.required.upper()}\n"
            f"названо: {len(self.used)}"
        )
        if self.result:
            text += "\n\n" + self.result
            return GameView(True, text, None, finished=True)
        text += "\n\n" + (note or "пиши город")
        return GameView(True, text)

    def _miss(self, reason: str) -> GameView:
        self.mistakes += 1
        if self.mistakes >= 3:
            self.result = "три промаха. братан выиграл, но настроение всё равно капнуло"
            return self.render()
        return GameView(False, reason=f"{reason} ({self.mistakes}/3)")

    def move_text(self, text: str, user_id: int) -> GameView | None:
        if user_id != self.user_id:
            return None
        if self.result:
            return self.render()
        name = city_name(text)
        if not name:
            return self._miss("не знаю такой город. попробуй ещё")
        key = city_key(name)
        if key in self.used:
            return self._miss("этот город уже был")
        if first_letter(name) != self.required:
            return self._miss(f"надо город на {self.required.upper()}")
        self.used.add(key)
        self.last = name
        self.mistakes = 0
        self.required = next_letter(name)
        bot_city = pick_city(self.required, self.used)
        if not bot_city:
            self.result = f"я не знаю город на {self.required.upper()}. ты выиграл, братан"
            return self.render()
        self.used.add(city_key(bot_city))
        self.last = bot_city
        self.required = next_letter(bot_city)
        return self.render(f"братан: {bot_city}. тебе на {self.required.upper()}")


# ---------- pong ----------

class Pong(BaseGame):
    W = 13
    H = 7

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.p1 = 2
        self.p2 = 2
        self.ball_x = self.W // 2
        self.ball_y = self.H // 2
        self.vx = random.choice((-1, 1))
        self.vy = random.choice((-1, 1))
        self.score1 = 0
        self.score2 = 0
        self.result = ""

    def _board_text(self) -> str:
        rows = ["+" + "-" * self.W + "+"]
        for y in range(self.H):
            row = []
            for x in range(self.W):
                char = " "
                if x == 0 and self.p1 <= y < self.p1 + 2:
                    char = "#"
                if x == self.W - 1 and self.p2 <= y < self.p2 + 2:
                    char = "#"
                if x == self.ball_x and y == self.ball_y:
                    char = "o"
                row.append(char)
            rows.append("|" + "".join(row) + "|")
        rows.append("+" + "-" * self.W + "+")
        return "\n".join(rows)

    def render(self) -> GameView:
        text = f"🏓 пингпонг · ты {self.score1} : {self.score2} братан"
        if self.result:
            text += "\n\n" + self.result
        else:
            text += "\n\nжми ⬆️/⬇️, чтобы двигать платформу"
        text += "\n<pre>" + self._board_text() + "</pre>"
        keyboard = None
        if not self.result:
            keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="⬆️", callback_data=f"pong:{self.id}:up"),
                InlineKeyboardButton(text="⬇️", callback_data=f"pong:{self.id}:down"),
            ]])
        return GameView(True, text, keyboard, finished=bool(self.result))

    def _reset_ball(self, toward: int):
        self.ball_x = self.W // 2
        self.ball_y = self.H // 2
        self.vx = toward
        self.vy = random.choice((-1, 0, 1)) or 1

    def _bot_paddle(self):
        if random.random() < 0.15:
            return
        target = self.ball_y if self.vx > 0 else self.H // 2
        if self.p2 + 1 < target:
            self.p2 += 1
        elif self.p2 > target:
            self.p2 -= 1
        self.p2 = max(0, min(self.H - 2, self.p2))

    def _tick(self):
        self.ball_x += self.vx
        self.ball_y += self.vy
        if self.ball_y < 0:
            self.ball_y = 0
            self.vy = 1
        elif self.ball_y >= self.H:
            self.ball_y = self.H - 1
            self.vy = -1

        if self.ball_x <= 0:
            if self.p1 <= self.ball_y < self.p1 + 2:
                self.ball_x = 1
                self.vx = 1
                self.vy = random.choice((-1, 0, 1)) or 1
            else:
                self.score2 += 1
                self._reset_ball(-1)
        elif self.ball_x >= self.W - 1:
            if self.p2 <= self.ball_y < self.p2 + 2:
                self.ball_x = self.W - 2
                self.vx = -1
                self.vy = random.choice((-1, 0, 1)) or -1
            else:
                self.score1 += 1
                self._reset_ball(1)

        if self.score1 >= 5:
            self.result = f"ты победил {self.score1}:{self.score2}, братан! 🏓"
        elif self.score2 >= 5:
            self.result = f"братан победил {self.score2}:{self.score1}. бывает"

    def callback(self, action: str, user_id: int) -> GameView:
        if user_id != self.user_id:
            return GameView(False, reason="это не твоя игра")
        if self.result:
            return GameView(False, reason="игра уже закончена")
        if action == "up":
            self.p1 = max(0, self.p1 - 1)
        elif action == "down":
            self.p1 = min(self.H - 2, self.p1 + 1)
        else:
            return GameView(False, reason="не понял движение")
        self._bot_paddle()
        self._tick()
        return self.render()


# ---------- chess ----------

UCI_RE = re.compile(r"^[a-h][1-8][a-h][1-8][qrbn]?$", re.I)
SAN_RE = re.compile(
    r"^(O-O(-O)?|0-0(-0)?|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](=[QRBN])?[+#]?)$",
    re.I,
)
VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}


class Chess(BaseGame):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.board = chess.Board()
        self.last = ""

    def _board_text(self) -> str:
        lines = []
        for rank in range(7, -1, -1):
            row = []
            for file in range(8):
                piece = self.board.piece_at(chess.square(file, rank))
                row.append(piece.unicode_symbol() if piece else "·")
            lines.append(f"{rank + 1} " + " ".join(row))
        lines.append("  a b c d e f g h")
        return "\n".join(lines)

    def _result(self) -> str:
        if self.board.is_checkmate():
            if self.board.turn == chess.WHITE:
                return "братан поставил мат. ты проиграл, но это жиза"
            return "ты поставил мат, братан! 🐟"
        if self.board.is_stalemate():
            return "пат. ничья"
        if self.board.is_insufficient_material():
            return "ничья: материала не хватает"
        if self.board.can_claim_threefold_repetition():
            return "ничья: повторение"
        if self.board.is_game_over():
            return "игра окончена"
        return ""

    def render(self, note: str = "") -> GameView:
        text = "♟ шахматы · ты белые, братан чёрный"
        if note:
            text += "\n" + note
        if self.last:
            text += "\n" + self.last
        text += "\n<pre>" + self._board_text() + "</pre>"
        if self.board.is_game_over():
            text += "\n\n" + self._result()
            return GameView(True, text, None, finished=True)
        text += "\n\nтвой ход. пиши uci (e2e4) или san (Nf3)"
        return GameView(True, text)

    def _parse(self, text: str):
        text = text.strip().replace("0-0-0", "O-O-O").replace("0-0", "O-O")
        for parser in (self.board.parse_san, self.board.parse_uci):
            try:
                move = parser(text)
                if move in self.board.legal_moves:
                    return move
            except ValueError:
                continue
        return None

    def _looks_like_move(self, text: str) -> bool:
        text = text.strip().replace("0-0-0", "O-O-O").replace("0-0", "O-O")
        return bool(UCI_RE.fullmatch(text) or SAN_RE.fullmatch(text))

    def _bot_move(self):
        moves = list(self.board.legal_moves)
        if not moves:
            return None

        def score(move):
            value = random.random()
            if self.board.is_capture(move):
                victim = self.board.piece_at(move.to_square)
                if victim:
                    value += VALUES.get(victim.piece_type, 0)
            self.board.push(move)
            if self.board.is_checkmate():
                value += 1000
            elif self.board.is_check():
                value += 8
            self.board.pop()
            return value

        best = max(moves, key=score)
        return best

    def move_text(self, text: str, user_id: int) -> GameView | None:
        if user_id != self.user_id:
            return None
        if self.board.is_game_over():
            return self.render()
        move = self._parse(text)
        if move is None:
            if self._looks_like_move(text):
                return GameView(False, reason="такой ход нельзя, братан. попробуй ещё")
            return None
        san = self.board.san(move)
        self.board.push(move)
        self.last = f"ты: {san}"
        if self.board.is_game_over():
            return self.render()
        bot = self._bot_move()
        if bot is not None:
            bot_san = self.board.san(bot)
            self.board.push(bot)
            self.last += f" · братан: {bot_san}"
        return self.render()


# ---------- manager ----------

class GameManager:
    def __init__(self, store: PetStore):
        self.store = store
        self.games: dict[str, BaseGame] = {}
        self.by_user: dict[tuple[int, int], str] = {}

    def _key(self, chat_id: int, user_id: int) -> tuple[int, int]:
        return (chat_id, user_id)

    def _active(self, chat_id: int, user_id: int) -> BaseGame | None:
        game_id = self.by_user.get(self._key(chat_id, user_id))
        if not game_id:
            return None
        game = self.games.get(game_id)
        if game is None:
            self.by_user.pop(self._key(chat_id, user_id), None)
            return None
        if game.expired():
            self._remove(game)
            return None
        return game

    def _remove(self, game: BaseGame):
        self.games.pop(game.id, None)
        self.by_user.pop(self._key(game.chat_id, game.user_id), None)

    def _finish(self, game: BaseGame, view: GameView) -> GameView:
        state = self.store.get(game.chat_id, "", True)
        self.store.add_mood(state, game.mood)
        view.text += f"\n\n+{game.mood:.0f} настроения"
        view.keyboard = None
        view.finished = True
        self._remove(game)
        return view

    def _register(self, game: BaseGame, state: ChatState) -> GameView:
        active = self._active(game.chat_id, game.user_id)
        if active:
            return GameView(False, reason=f"сначала доиграй в {NAMES[active.kind]} или напиши /cancel")
        hunger, energy, _ = COSTS[game.kind]
        ok, reason = self.store.spend(state, hunger, energy)
        if not ok:
            return GameView(False, reason=reason)
        self.games[game.id] = game
        self.by_user[self._key(game.chat_id, game.user_id)] = game.id
        return game.render()

    def start(self, kind: str, chat_id: int, user_id: int, state: ChatState) -> GameView:
        if kind not in COSTS:
            return GameView(False, reason="нет такой игры")
        game_id = secrets.token_hex(3)
        while game_id in self.games:
            game_id = secrets.token_hex(3)
        if kind == "ttt":
            game = TicTacToe(game_id, chat_id, user_id, kind, COSTS[kind][2])
        elif kind == "pong":
            game = Pong(game_id, chat_id, user_id, kind, COSTS[kind][2])
        elif kind == "cities":
            game = Cities(game_id, chat_id, user_id, kind, COSTS[kind][2])
        else:
            game = Chess(game_id, chat_id, user_id, kind, COSTS[kind][2])
        return self._register(game, state)

    def callback(self, data: str, user_id: int) -> GameView | None:
        parts = data.split(":", 2)
        if len(parts) != 3:
            return None
        kind, game_id, action = parts
        game = self.games.get(game_id)
        if game is None:
            return GameView(False, reason="игра уже закончилась")
        if game.kind != kind:
            return None
        if game.user_id != user_id:
            return GameView(False, reason="это не твоя игра")
        if game.expired():
            self._remove(game)
            return GameView(False, reason="игра протухла. начни новую")
        view = game.callback(action, user_id)
        if view.finished:
            return self._finish(game, view)
        return view

    def chess_move(self, chat_id: int, user_id: int, text: str) -> GameView | None:
        game = self._active(chat_id, user_id)
        if game is None or game.kind != "chess":
            return None
        view = game.move_text(text, user_id)
        if view is None:
            return None
        if view.finished:
            return self._finish(game, view)
        return view

    def cities_move(self, chat_id: int, user_id: int, text: str) -> GameView | None:
        game = self._active(chat_id, user_id)
        if game is None or game.kind != "cities":
            return None
        view = game.move_text(text, user_id)
        if view is None:
            return None
        if view.finished:
            return self._finish(game, view)
        return view

    def cancel(self, chat_id: int, user_id: int) -> str:
        game = self._active(chat_id, user_id)
        if game is None:
            return "у тебя нет активной игры"
        self._remove(game)
        return f"ок, отменил {NAMES[game.kind]}. настроение не начисляю"

    @staticmethod
    def menu() -> tuple[str, InlineKeyboardMarkup]:
        text = (
            "во что играем, братан?\n\n"
            "🏓 пингпонг — 10 сытости, 15 энергии, +20 настроения\n"
            "♟ шахматы — 15 сытости, 20 энергии, +25 настроения\n"
            "🐟 крестики-нолики — 5 сытости, 10 энергии, +15 настроения\n"
            "🏙 города — 5 сытости, 10 энергии, +15 настроения"
        )
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏓 пингпонг", callback_data="menu:pong")],
            [InlineKeyboardButton(text="♟ шахматы", callback_data="menu:chess")],
            [InlineKeyboardButton(text="🐟 крестики-нолики", callback_data="menu:ttt")],
            [InlineKeyboardButton(text="🏙 города", callback_data="menu:cities")],
        ])
        return text, keyboard
