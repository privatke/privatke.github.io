import { Chess } from "./chess.js";
import { WORDS, WORD_SET } from "./words.js";

const tg = window.Telegram?.WebApp;
const params = new URLSearchParams(window.location.search);
const sessionId = params.get("s") || "";
const botUsername = params.get("b") || "";
const startGameParam = params.get("g") || "";
const hasSession = Boolean(sessionId && botUsername);

const screens = {
  home: document.getElementById("home"),
  pong: document.getElementById("pong"),
  chess: document.getElementById("chess"),
  ttt: document.getElementById("ttt"),
  wordle: document.getElementById("wordle"),
};
const backBtn = document.getElementById("back");
const overlay = document.getElementById("overlay");
const resultKicker = document.getElementById("result-kicker");
const resultTitle = document.getElementById("result-title");
const resultDetail = document.getElementById("result-detail");
const resultReward = document.getElementById("result-reward");
const claimBtn = document.getElementById("claim");
const againBtn = document.getElementById("again");
const toast = document.getElementById("toast");

const GAME_NAMES = { pong: "пингпонг", chess: "шахматы", ttt: "крестики-нолики", wordle: "wordle" };
const REWARDS = {
  pong: "−10 сытости · −15 энергии · +20 настроения",
  chess: "−15 сытости · −20 энергии · +25 настроения",
  ttt: "−5 сытости · −10 энергии · +15 настроения",
  wordle: "−5 сытости · −10 энергии · +15 настроения",
};

let currentGame = null;
let lastGame = null;
let lastResult = null;
let lastDetail = "";
let toastTimer = 0;
let settleTimer = 0;
let settled = false;

try {
  if (tg) {
    tg.ready();
    tg.expand();
    tg.setHeaderColor?.("#f4f1e8");
    tg.setBackgroundColor?.("#f4f1e8");
    tg.BackButton?.onClick(() => goHome());
    tg.disableVerticalSwipes?.();
  }
} catch (error) {
  console.warn("telegram init", error);
}

if (!hasSession) {
  window.setTimeout(() => showToast("демо-режим: награда не отправится в чат"), 500);
  claimBtn.textContent = "закрыть (демо)";
}

function showToast(text) {
  toast.textContent = text;
  toast.hidden = false;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => { toast.hidden = true; }, 2600);
}

function haptic(type = "light") {
  try {
    if (type === "success") tg?.HapticFeedback?.notificationOccurred("success");
    else if (type === "error") tg?.HapticFeedback?.notificationOccurred("error");
    else tg?.HapticFeedback?.impactOccurred(type);
  } catch (_) { /* ignore */ }
}

function setScreen(name) {
  Object.entries(screens).forEach(([key, el]) => el.classList.toggle("active", key === name));
  backBtn.hidden = name === "home";
  if (tg?.BackButton) name === "home" ? tg.BackButton.hide() : tg.BackButton.show();
}

function stopGame(game) {
  if (game === "pong") stopPong();
  if (game === "chess") stopChess();
  if (game === "ttt") stopTtt();
  if (game === "wordle") stopWordle();
}

function startGame(game) {
  if (currentGame) stopGame(currentGame);
  window.clearTimeout(settleTimer);
  settled = false;
  overlay.hidden = true;
  currentGame = game;
  setScreen(game);
  if (game === "pong") startPong();
  if (game === "chess") startChess();
  if (game === "ttt") startTtt();
  if (game === "wordle") startWordle();
}

function goHome() {
  if (currentGame) stopGame(currentGame);
  window.clearTimeout(settleTimer);
  currentGame = null;
  overlay.hidden = true;
  setScreen("home");
}

document.querySelectorAll("[data-game]").forEach((button) => {
  button.addEventListener("click", () => startGame(button.dataset.game));
});
document.querySelectorAll("[data-home]").forEach((button) => {
  button.addEventListener("click", goHome);
});
backBtn.addEventListener("click", goHome);

function finishGame(game, result, detail) {
  lastGame = game;
  lastResult = result;
  lastDetail = detail || "";
  stopGame(game);
  resultKicker.textContent = GAME_NAMES[game];
  resultTitle.textContent = result === "win" ? "ты выиграл, братан" : result === "lose" ? "братан выиграл" : "ничья";
  resultDetail.textContent = detail || "";
  const native = hasSession && Boolean(tg?.sendData);
  resultReward.textContent = native
    ? `${REWARDS[game]} · начисляется автоматически…`
    : `${REWARDS[game]} · забрать в чате`;
  overlay.hidden = false;
  if (result === "win") {
    confetti();
    haptic("success");
  } else {
    haptic(result === "lose" ? "error" : "light");
  }
  if (native) settle();
}

function settle() {
  window.clearTimeout(settleTimer);
  if (settled) return;
  if (!hasSession) {
    overlay.hidden = true;
    goHome();
    showToast("это демо. открой игру из чата, чтобы получить награду");
    return;
  }
  if (tg?.sendData) {
    settled = true;
    const payload = {
      v: 1,
      s: sessionId,
      b: botUsername,
      game: lastGame,
      result: lastResult,
      detail: lastDetail,
    };
    try {
      tg.sendData(JSON.stringify(payload));
      return;
    } catch (error) {
      settled = false;
      console.warn(error);
    }
  }
  const gameCode = { pong: "p", chess: "c", ttt: "t", wordle: "w" }[lastGame];
  const resultCode = { win: "w", lose: "l", draw: "d" }[lastResult];
  if (!gameCode || !resultCode) {
    showToast("не понял результат. попробуй ещё");
    return;
  }
  const payload = `g=${sessionId}${gameCode}${resultCode}`;
  const url = `https://t.me/${botUsername}?start=${encodeURIComponent(payload)}`;
  try {
    if (tg?.openTelegramLink) tg.openTelegramLink(url);
    else window.location.href = url;
    showToast("открой бота и нажми «старт» — награда придёт в чат");
  } catch (error) {
    console.warn(error);
    showToast("не получилось открыть бота. попробуй ещё");
  }
}

claimBtn.addEventListener("click", settle);

againBtn.addEventListener("click", () => {
  if (!lastGame) return;
  startGame(lastGame);
});

function confetti() {
  const colors = ["#e01b24", "#8a5ad8", "#3fd0c9", "#ffd400", "#00b800"];
  for (let i = 0; i < 32; i += 1) {
    const piece = document.createElement("i");
    piece.className = "confetti";
    piece.style.left = `${Math.random() * 100}vw`;
    piece.style.background = colors[i % colors.length];
    piece.style.setProperty("--dx", `${Math.random() * 100 - 50}px`);
    piece.style.animationDelay = `${Math.random() * 0.25}s`;
    piece.style.transform = `rotate(${Math.random() * 360}deg)`;
    document.body.appendChild(piece);
    window.setTimeout(() => piece.remove(), 2200);
  }
}

/* ---------------- pong ---------------- */

const pongCanvas = document.getElementById("pong-canvas");
const pongCtx = pongCanvas.getContext("2d");
const pongScore = document.getElementById("pong-score");
const PW = 360;
const PH = 480;
const DPR = Math.min(2, window.devicePixelRatio || 1);
pongCanvas.width = PW * DPR;
pongCanvas.height = PH * DPR;
pongCtx.setTransform(DPR, 0, 0, DPR, 0, 0);

const P = {
  running: false,
  raf: 0,
  last: 0,
  pw: 9,
  ph: 66,
  px: 16,
  ax: PW - 16 - 9,
  py: PH / 2 - 33,
  ay: PH / 2 - 33,
  targetY: PH / 2 - 33,
  ball: { x: PW / 2, y: PH / 2, vx: 0, vy: 0, r: 7 },
  speed: 255,
  score1: 0,
  score2: 0,
  serve: 0,
  trail: [],
  flash: 0,
};

function pongReset(serveDirection) {
  P.ball.x = PW / 2;
  P.ball.y = PH / 2;
  P.ball.vx = serveDirection * P.speed;
  P.ball.vy = (Math.random() * 2 - 1) * 190;
  if (Math.abs(P.ball.vy) < 55) P.ball.vy = 55 * (Math.random() < 0.5 ? -1 : 1);
  P.serve = 0.65;
  P.trail = [];
}

function startPong() {
  P.score1 = 0;
  P.score2 = 0;
  P.py = PH / 2 - P.ph / 2;
  P.ay = PH / 2 - P.ph / 2;
  P.targetY = P.py;
  P.speed = 255;
  P.flash = 0;
  pongScore.textContent = "0 : 0";
  pongReset(Math.random() < 0.5 ? -1 : 1);
  P.running = true;
  P.last = performance.now();
  window.cancelAnimationFrame(P.raf);
  P.raf = window.requestAnimationFrame(pongLoop);
}

function stopPong() {
  P.running = false;
  window.cancelAnimationFrame(P.raf);
}

function pongLoop(now) {
  if (!P.running) return;
  const dt = Math.min(0.034, Math.max(0.001, (now - P.last) / 1000));
  P.last = now;
  pongUpdate(dt);
  pongDraw();
  if (P.running) P.raf = window.requestAnimationFrame(pongLoop);
}

function pongUpdate(dt) {
  P.py += (P.targetY - P.py) * Math.min(1, dt * 20);
  P.py = Math.max(0, Math.min(PH - P.ph, P.py));

  const aiTarget = (P.ball.vx > 0 ? P.ball.y - P.ph / 2 : PH / 2 - P.ph / 2) + Math.sin(P.last / 500) * 8;
  const aiSpeed = 250;
  const delta = aiTarget - P.ay;
  P.ay += Math.max(-aiSpeed * dt, Math.min(aiSpeed * dt, delta));
  P.ay = Math.max(0, Math.min(PH - P.ph, P.ay));

  P.flash = Math.max(0, P.flash - dt * 3);

  if (P.serve > 0) {
    P.serve -= dt;
    return;
  }

  const ball = P.ball;
  ball.x += ball.vx * dt;
  ball.y += ball.vy * dt;

  if (ball.y - ball.r < 0) {
    ball.y = ball.r;
    ball.vy = Math.abs(ball.vy);
  } else if (ball.y + ball.r > PH) {
    ball.y = PH - ball.r;
    ball.vy = -Math.abs(ball.vy);
  }

  P.trail.push({ x: ball.x, y: ball.y, life: 1 });
  if (P.trail.length > 16) P.trail.shift();
  P.trail.forEach((point) => { point.life -= dt * 2.4; });

  if (ball.vx < 0 && ball.x - ball.r <= P.px + P.pw && ball.x + ball.r >= P.px) {
    if (ball.y + ball.r >= P.py && ball.y - ball.r <= P.py + P.ph) {
      ball.x = P.px + P.pw + ball.r;
      ball.vx = Math.abs(ball.vx);
      ball.vy += (ball.y - (P.py + P.ph / 2)) * 7;
      ball.vy = Math.max(-330, Math.min(330, ball.vy));
      P.speed = Math.min(430, P.speed + 8);
      haptic("light");
    }
  }

  if (ball.vx > 0 && ball.x + ball.r >= P.ax && ball.x - ball.r <= P.ax + P.pw) {
    if (ball.y + ball.r >= P.ay && ball.y - ball.r <= P.ay + P.ph) {
      ball.x = P.ax - ball.r;
      ball.vx = -Math.abs(ball.vx);
      ball.vy += (ball.y - (P.ay + P.ph / 2)) * 6;
      ball.vy = Math.max(-330, Math.min(330, ball.vy));
      P.speed = Math.min(430, P.speed + 8);
      haptic("light");
    }
  }

  if (ball.x + ball.r < -4) {
    P.score2 += 1;
    pongPoint(-1);
  } else if (ball.x - ball.r > PW + 4) {
    P.score1 += 1;
    pongPoint(1);
  }
}

function pongPoint(serveDirection) {
  pongScore.textContent = `${P.score1} : ${P.score2}`;
  P.flash = 1;
  haptic("light");
  if (P.score1 >= 5 || P.score2 >= 5) {
    P.running = false;
    finishGame("pong", P.score1 > P.score2 ? "win" : "lose", `${P.score1} : ${P.score2}`);
    return;
  }
  pongReset(serveDirection);
}

function pongDraw() {
  const ctx = pongCtx;
  ctx.clearRect(0, 0, PW, PH);
  ctx.fillStyle = "#f4f1e8";
  ctx.fillRect(0, 0, PW, PH);

  if (P.flash > 0) {
    ctx.fillStyle = `rgba(224, 27, 36, ${P.flash * 0.12})`;
    ctx.fillRect(0, 0, PW, PH);
  }

  ctx.save();
  ctx.strokeStyle = "rgba(17, 17, 17, 0.22)";
  ctx.lineWidth = 2;
  ctx.setLineDash([8, 10]);
  ctx.beginPath();
  ctx.moveTo(PW / 2, 16);
  ctx.lineTo(PW / 2, PH - 16);
  ctx.stroke();
  ctx.restore();

  for (const point of P.trail) {
    if (point.life <= 0) continue;
    ctx.beginPath();
    ctx.fillStyle = `rgba(224, 27, 36, ${point.life * 0.22})`;
    ctx.arc(point.x, point.y, P.ball.r * (0.5 + point.life * 0.8), 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.fillStyle = "#111111";
  roundRect(ctx, P.ax, P.ay, P.pw, P.ph, 5);
  ctx.fill();
  ctx.fillStyle = "#e01b24";
  roundRect(ctx, P.px, P.py, P.pw, P.ph, 5);
  ctx.fill();

  ctx.beginPath();
  ctx.fillStyle = "#111111";
  ctx.arc(P.ball.x, P.ball.y, P.ball.r + 2, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.fillStyle = "#3fd0c9";
  ctx.arc(P.ball.x, P.ball.y, P.ball.r, 0, Math.PI * 2);
  ctx.fill();
}

function roundRect(ctx, x, y, w, h, radius) {
  const r = Math.min(radius, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function pongPointer(event) {
  if (!P.running) return;
  const rect = pongCanvas.getBoundingClientRect();
  const y = ((event.clientY - rect.top) / rect.height) * PH;
  P.targetY = Math.max(0, Math.min(PH - P.ph, y - P.ph / 2));
}

pongCanvas.addEventListener("pointerdown", (event) => {
  event.preventDefault();
  pongCanvas.setPointerCapture?.(event.pointerId);
  pongPointer(event);
});
pongCanvas.addEventListener("pointermove", (event) => {
  if (event.buttons || event.pointerType === "touch") {
    event.preventDefault();
    pongPointer(event);
  }
});

window.addEventListener("keydown", (event) => {
  if (currentGame !== "pong") return;
  if (["ArrowUp", "w", "W", "ц", "Ц"].includes(event.key)) {
    P.targetY = Math.max(0, P.targetY - 34);
    event.preventDefault();
  }
  if (["ArrowDown", "s", "S", "ы", "Ы"].includes(event.key)) {
    P.targetY = Math.min(PH - P.ph, P.targetY + 34);
    event.preventDefault();
  }
});

/* ---------------- chess ---------------- */

const chessBoardEl = document.getElementById("chess-board");
const chessStatus = document.getElementById("chess-status");
const FILES = "abcdefgh";
const PIECES = {
  w: { k: "♔", q: "♕", r: "♖", b: "♗", n: "♘", p: "♙" },
  b: { k: "♚", q: "♛", r: "♜", b: "♝", n: "♞", p: "♟" },
};
const PIECE_VALUE = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };

let chessGame = null;
let chessSelected = null;
let chessLastMove = null;
let chessBotTimer = 0;
let chessOver = false;

function startChess() {
  stopChess();
  chessGame = new Chess();
  chessSelected = null;
  chessLastMove = null;
  chessOver = false;
  chessStatus.textContent = "твой ход";
  buildChessBoard();
  renderChess();
}

function stopChess() {
  window.clearTimeout(chessBotTimer);
}

function buildChessBoard() {
  chessBoardEl.innerHTML = "";
  for (let rank = 8; rank >= 1; rank -= 1) {
    for (let file = 0; file < 8; file += 1) {
      const square = FILES[file] + rank;
      const cell = document.createElement("button");
      cell.type = "button";
      cell.className = `sq ${(file + rank) % 2 === 0 ? "light" : "dark"}`;
      cell.dataset.square = square;
      cell.setAttribute("aria-label", square);
      chessBoardEl.appendChild(cell);
    }
  }
  chessBoardEl.onclick = (event) => {
    const cell = event.target.closest(".sq");
    if (cell) onChessSquare(cell.dataset.square);
  };
}

function chessMap() {
  const map = {};
  for (const row of chessGame.board()) {
    for (const piece of row) {
      if (piece) map[piece.square] = piece;
    }
  }
  return map;
}

function kingSquare(color) {
  const map = chessMap();
  return Object.keys(map).find((square) => map[square].type === "k" && map[square].color === color) || null;
}

function renderChess() {
  if (!chessGame) return;
  const map = chessMap();
  const legal = chessSelected
    ? chessGame.moves({ square: chessSelected, verbose: true }).map((move) => move.to)
    : [];
  const checkSquare = chessGame.in_check() ? kingSquare(chessGame.turn()) : null;

  chessBoardEl.querySelectorAll(".sq").forEach((cell) => {
    const square = cell.dataset.square;
    const piece = map[square];
    cell.className = `sq ${(FILES.indexOf(square[0]) + Number(square[1])) % 2 === 0 ? "light" : "dark"}`;
    cell.innerHTML = piece
      ? `<span class="piece ${piece.color}">${PIECES[piece.color][piece.type]}</span>`
      : "";
    if (square === chessSelected) cell.classList.add("selected");
    if (legal.includes(square)) {
      cell.classList.add("legal");
      if (piece) cell.classList.add("capture");
    }
    if (square === checkSquare) cell.classList.add("check");
    if (chessLastMove && square === chessLastMove.to) {
      cell.classList.add("moved");
      if (chessLastMove.capture) cell.classList.add("capture-flash");
    }
  });
}

function onChessSquare(square) {
  if (!chessGame || chessOver || chessGame.turn() !== "w") return;
  const piece = chessGame.get(square);

  if (chessSelected) {
    const from = chessSelected;
    const capture = Boolean(chessGame.get(square));
    try {
      const move = chessGame.move({ from, to: square, promotion: "q" });
      if (move) {
        chessSelected = null;
        chessLastMove = { to: square, capture };
        renderChess();
        haptic("light");
        if (checkChessEnd()) return;
        chessStatus.textContent = "братан думает…";
        window.clearTimeout(chessBotTimer);
        chessBotTimer = window.setTimeout(chessBotMove, 420);
        return;
      }
    } catch (_) { /* illegal move */ }
  }

  if (piece && piece.color === "w") {
    chessSelected = square;
    haptic("light");
    renderChess();
  } else {
    chessSelected = null;
    renderChess();
  }
}

function chessBotMove() {
  if (!chessGame || chessOver || chessGame.turn() !== "b") return;
  const moves = chessGame.moves({ verbose: true });
  if (!moves.length) {
    checkChessEnd();
    return;
  }
  let best = null;
  let bestScore = -Infinity;
  for (const move of moves) {
    let score = Math.random() * 0.8;
    if (move.capture) {
      const victim = move.captured ? PIECE_VALUE[move.captured] || 0 : 1;
      score += victim * 1.5;
    }
    chessGame.move(move);
    if (chessGame.in_checkmate()) score += 1000;
    else if (chessGame.in_check()) score += 8;
    chessGame.undo();
    if (score > bestScore) {
      bestScore = score;
      best = move;
    }
  }
  const capture = Boolean(chessGame.get(best.to));
  chessGame.move(best);
  chessLastMove = { to: best.to, capture };
  renderChess();
  haptic("light");
  if (checkChessEnd()) return;
  chessStatus.textContent = chessGame.in_check() ? "шах, братан" : "твой ход";
}

function checkChessEnd() {
  if (!chessGame) return true;
  if (chessGame.in_checkmate()) {
    chessOver = true;
    const result = chessGame.turn() === "w" ? "lose" : "win";
    chessBotTimer = window.setTimeout(() => finishGame("chess", result, "мат"), 380);
    return true;
  }
  if (chessGame.in_draw() || chessGame.in_stalemate() || chessGame.insufficient_material()) {
    chessOver = true;
    chessBotTimer = window.setTimeout(() => finishGame("chess", "draw", "ничья"), 320);
    return true;
  }
  return false;
}

/* ---------------- tic-tac-toe ---------------- */

const tttBoardEl = document.getElementById("ttt-board");
const tttStatus = document.getElementById("ttt-status");
const TTT_LINES = [
  [0, 1, 2], [3, 4, 5], [6, 7, 8],
  [0, 3, 6], [1, 4, 7], [2, 5, 8],
  [0, 4, 8], [2, 4, 6],
];
const TTT = { board: Array(9).fill(""), busy: false, over: false, timer: 0, winLine: [] };

function startTtt() {
  stopTtt();
  TTT.board = Array(9).fill("");
  TTT.busy = false;
  TTT.over = false;
  TTT.winLine = [];
  tttStatus.textContent = "твой ход";
  renderTtt();
}

function stopTtt() {
  window.clearTimeout(TTT.timer);
}

function renderTtt(placedIndex = -1) {
  tttBoardEl.innerHTML = "";
  TTT.board.forEach((cell, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "ttt-cell";
    if (cell === "fish") button.classList.add("fish");
    if (cell === "bee") button.classList.add("bee");
    if (TTT.winLine.includes(index)) button.classList.add("win");
    if (index === placedIndex) button.classList.add("pop");
    button.innerHTML = cell === "fish" ? "<span>🐟</span>" : cell === "bee" ? "<span>🐝</span>" : "";
    button.disabled = TTT.over || TTT.busy || Boolean(cell);
    button.addEventListener("click", () => onTttCell(index));
    tttBoardEl.appendChild(button);
  });
}

function onTttCell(index) {
  if (TTT.over || TTT.busy || TTT.board[index]) return;
  TTT.board[index] = "fish";
  TTT.busy = true;
  haptic("light");
  renderTtt(index);
  const result = tttResult();
  if (result) return;
  tttStatus.textContent = "братан думает…";
  TTT.timer = window.setTimeout(botTtt, 380);
}

function botTtt() {
  if (TTT.over) return;
  const empty = TTT.board.map((cell, index) => cell ? -1 : index).filter((index) => index >= 0);
  if (!empty.length) return;
  let choice = -1;
  for (const mark of ["bee", "fish"]) {
    for (const index of empty) {
      TTT.board[index] = mark;
      const winner = tttWinner();
      TTT.board[index] = "";
      if (winner === mark) {
        choice = index;
        break;
      }
    }
    if (choice >= 0) break;
  }
  if (choice < 0 && !TTT.board[4]) choice = 4;
  if (choice < 0) {
    for (const index of [0, 2, 6, 8]) {
      if (!TTT.board[index]) { choice = index; break; }
    }
  }
  if (choice < 0) choice = empty[Math.floor(Math.random() * empty.length)];
  TTT.board[choice] = "bee";
  TTT.busy = false;
  haptic("light");
  renderTtt(choice);
  tttResult();
  if (!TTT.over) tttStatus.textContent = "твой ход";
}

function tttWinner() {
  for (const line of TTT_LINES) {
    const [a, b, c] = line;
    if (TTT.board[a] && TTT.board[a] === TTT.board[b] && TTT.board[a] === TTT.board[c]) {
      return TTT.board[a];
    }
  }
  return null;
}

function tttResult() {
  const winner = tttWinner();
  if (winner) {
    TTT.over = true;
    TTT.winLine = TTT_LINES.find((line) => {
      const [a, b, c] = line;
      return TTT.board[a] && TTT.board[a] === TTT.board[b] && TTT.board[a] === TTT.board[c];
    }) || [];
    renderTtt();
    tttStatus.textContent = winner === "fish" ? "ты выиграл" : "братан выиграл";
    TTT.timer = window.setTimeout(() => finishGame("ttt", winner === "fish" ? "win" : "lose", winner === "fish" ? "🐟 победила" : "🐝 победила"), 650);
    return true;
  }
  if (TTT.board.every(Boolean)) {
    TTT.over = true;
    renderTtt();
    tttStatus.textContent = "ничья";
    TTT.timer = window.setTimeout(() => finishGame("ttt", "draw", "ничья"), 500);
    return true;
  }
  return false;
}

/* ---------------- wordle ---------------- */

const wordleBoardEl = document.getElementById("wordle-board");
const wordleKeyboardEl = document.getElementById("wordle-keyboard");
const wordleStatus = document.getElementById("wordle-status");
const WORDLE = {
  answer: "",
  guesses: [],
  states: [],
  current: "",
  keys: {},
  over: false,
  revealRow: -1,
  timer: 0,
};
const KEY_ROWS = [
  "йцукенгшщзхъ".split(""),
  "фывапролджэ".split(""),
  ["enter", ..."ячсмитьбю".split(""), "back"],
];

function startWordle() {
  stopWordle();
  const pool = WORDS.length ? WORDS : ["слово"];
  WORDLE.answer = pool[Math.floor(Math.random() * pool.length)];
  WORDLE.guesses = [];
  WORDLE.states = [];
  WORDLE.current = "";
  WORDLE.keys = {};
  WORDLE.over = false;
  WORDLE.revealRow = -1;
  wordleStatus.textContent = "угадай слово из 5 букв";
  renderWordle();
  renderWordleKeyboard();
}

function stopWordle() {
  window.clearTimeout(WORDLE.timer);
}

function wordleState(guess, answer) {
  const result = Array(5).fill("absent");
  const counts = {};
  for (let i = 0; i < 5; i += 1) {
    if (guess[i] === answer[i]) result[i] = "correct";
    else counts[answer[i]] = (counts[answer[i]] || 0) + 1;
  }
  for (let i = 0; i < 5; i += 1) {
    if (result[i] === "correct") continue;
    if ((counts[guess[i]] || 0) > 0) {
      result[i] = "present";
      counts[guess[i]] -= 1;
    }
  }
  return result;
}

function renderWordle() {
  wordleBoardEl.innerHTML = "";
  for (let row = 0; row < 6; row += 1) {
    const rowEl = document.createElement("div");
    rowEl.className = "wordle-row";
    for (let col = 0; col < 5; col += 1) {
      const tile = document.createElement("div");
      tile.className = "wordle-tile";
      let letter = "";
      if (row < WORDLE.guesses.length) {
        letter = WORDLE.guesses[row][col];
        tile.classList.add(WORDLE.states[row][col]);
        if (row === WORDLE.revealRow) tile.classList.add("reveal");
      } else if (row === WORDLE.guesses.length && col < WORDLE.current.length) {
        letter = WORDLE.current[col];
        tile.classList.add("filled");
      }
      tile.textContent = letter;
      rowEl.appendChild(tile);
    }
    wordleBoardEl.appendChild(rowEl);
  }
}

function renderWordleKeyboard() {
  wordleKeyboardEl.innerHTML = "";
  KEY_ROWS.forEach((keys) => {
    const rowEl = document.createElement("div");
    rowEl.className = "wordle-krow";
    keys.forEach((key) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "wordle-key";
      button.textContent = key === "back" ? "⌫" : key === "enter" ? "ввод" : key;
      if (key === "enter" || key === "back") button.classList.add("wide");
      const state = WORDLE.keys[key];
      if (state) button.classList.add(state);
      button.addEventListener("click", () => wordleKey(key));
      rowEl.appendChild(button);
    });
    wordleKeyboardEl.appendChild(rowEl);
  });
}

function wordleShake(message) {
  wordleBoardEl.classList.remove("shake");
  void wordleBoardEl.offsetWidth;
  wordleBoardEl.classList.add("shake");
  window.setTimeout(() => wordleBoardEl.classList.remove("shake"), 320);
  if (message) showToast(message);
  haptic("error");
}

function wordleKey(key) {
  if (!currentGame || currentGame !== "wordle" || WORDLE.over) return;
  if (key === "enter") {
    submitWordle();
    return;
  }
  if (key === "back") {
    WORDLE.current = WORDLE.current.slice(0, -1);
    renderWordle();
    return;
  }
  if (/^[а-я]$/.test(key) && WORDLE.current.length < 5) {
    WORDLE.current += key;
    haptic("light");
    renderWordle();
  }
}

function submitWordle() {
  if (WORDLE.current.length !== 5) {
    wordleShake("нужно 5 букв");
    return;
  }
  if (!WORD_SET.has(WORDLE.current)) {
    wordleShake("такого слова нет");
    return;
  }
  const guess = WORDLE.current;
  const states = wordleState(guess, WORDLE.answer);
  WORDLE.guesses.push(guess);
  WORDLE.states.push(states);
  WORDLE.current = "";
  WORDLE.revealRow = WORDLE.guesses.length - 1;
  for (let i = 0; i < 5; i += 1) {
    const letter = guess[i];
    const state = states[i];
    const old = WORDLE.keys[letter];
    if (state === "correct" || (state === "present" && old !== "correct") || (!old && state === "absent")) {
      WORDLE.keys[letter] = state;
    }
  }
  renderWordle();
  renderWordleKeyboard();
  haptic("light");
  if (guess === WORDLE.answer) {
    WORDLE.over = true;
    wordleStatus.textContent = "угадал!";
    WORDLE.timer = window.setTimeout(() => finishGame("wordle", "win", `${WORDLE.guesses.length}/6`), 500);
    return;
  }
  if (WORDLE.guesses.length >= 6) {
    WORDLE.over = true;
    wordleStatus.textContent = `слово: ${WORDLE.answer}`;
    WORDLE.timer = window.setTimeout(() => finishGame("wordle", "lose", `слово: ${WORDLE.answer}`), 500);
    return;
  }
  wordleStatus.textContent = `попытка ${WORDLE.guesses.length + 1} из 6`;
}

window.addEventListener("keydown", (event) => {
  if (currentGame !== "wordle") return;
  if (event.key === "Enter") {
    event.preventDefault();
    wordleKey("enter");
    return;
  }
  if (event.key === "Backspace") {
    event.preventDefault();
    wordleKey("back");
    return;
  }
  const letter = event.key.toLowerCase().replace("ё", "е");
  if (/^[а-я]$/.test(letter)) {
    event.preventDefault();
    wordleKey(letter);
  }
});

/* ---------------- boot ---------------- */

if (GAME_NAMES[startGameParam]) {
  startGame(startGameParam);
} else {
  setScreen("home");
}
