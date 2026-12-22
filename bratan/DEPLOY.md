# Как запустить Братана без домашнего ПК

[![Deploy to FadeHost](https://fadehost.com/deploy-button.svg)](https://laplace.fadehost.com/register?intent=bot&repo=https://github.com/privatke/privatke.github.io)

Боту нужен только процесс на Python с доступом в интернет: Telegram (long polling) и NVIDIA API.
Mini App уже лежит на GitHub Pages и от домашнего ПК не зависит.

## Что подготовлено в репозитории

- `main.py` — точка входа для FadeHost (`python main.py`).
- `requirements.txt` — зависимости для FadeHost.
- `bratan/.env.fadehost.example` — список переменных окружения для панели.
- `bratan/Dockerfile`, `docker-compose.yml`, `bratan/deploy/bratan.service` — для VPS.
- Код сам понимает, что запущен на PaaS: если есть `/data`, база и лог пишутся туда
  (`/data/bratan.sqlite3`, `/data/bratan.log`).
- `BRATAN_BOT_TOKEN`, `TELEGRAM_BOT_TOKEN` и `BOT_TOKEN` взаимозаменяемы.

## Что переносим на хостинг

- код из GitHub-репозитория `privatke/privatke.github.io` (папка `bratan/` + `main.py` + `requirements.txt`);
- секреты в переменные окружения панели (не в git!);
- базу состояния — согласованный бэкап `bratan/data/bratan-backup.sqlite3`
  (он уже сделан локально, в git не попадает).

Если нужно пересоздать бэкап базы (WAL нельзя копировать по одному файлу):

```powershell
python -c "import sqlite3; src=sqlite3.connect(r'bratan/data/bratan.sqlite3'); dst=sqlite3.connect(r'bratan/data/bratan-backup.sqlite3'); src.backup(dst); dst.close(); src.close()"
```

## Вариант 1: FadeHost — бесплатно, 24/7 (рекомендуется)

Бесплатный тариф: 1 бот, 256 МБ RAM, 0.25 vCPU, 3 ГБ постоянного диска, без карты
и без продлений. Long polling не засыпает, порт для входящих не нужен.
Исходящие HTTPS-соединения на 443 открыты, поэтому Telegram и NVIDIA API доступны.

### Шаги

1. Зарегистрируйся на FadeHost через GitHub (или почту) — GitHub-вход сразу верифицирован.
2. Открой кнопку **Deploy to FadeHost** выше или в панели:
   **Bots → Host a bot → Your own repository**.
3. Укажи:
   - GitHub repository: `https://github.com/privatke/privatke.github.io`
   - Branch: `main`
   - Язык: **Python** (если спросит — в репозитории есть и сайт, поэтому выбери Python вручную)
   - Start command: `python main.py` (если не подставился сам)
   - Plan: **Free**
4. В поле переменных окружения (или потом Settings → Environment variables) вставь:

```env
BRATAN_BOT_TOKEN=<токен от @BotFather>
BRATAN_CHAT_ID=-1002207512538
BRATAN_BRAIN=nvidia
NVIDIA_API_KEY=<твой ключ NVIDIA>
BRATAN_NVIDIA_MODEL=nvidia/nemotron-3-ultra-550b-a55b
BRATAN_NVIDIA_URL=https://integrate.api.nvidia.com/v1
BRATAN_WEBAPP_URL=https://privatke.github.io/webapp/
BRATAN_DB=/data/bratan.sqlite3
BRATAN_REPLY_CHANCE=0.08
BRATAN_STATUS_HOURS=10
BRATAN_REPLY_GAP=4
BRATAN_HISTORY=14
BRATAN_REPLY_CHARS=240
```

5. Нажми **Deploy** и дождись в логе `Bratan @bratan_kotoriba_bot is up`.
6. Останови бота кнопкой **Stop** в панели.
7. Открой вкладку **Files** и загрузи локальный файл
   `bratan/data/bratan-backup.sqlite3` как `/data/bratan.sqlite3`.
   Если там уже успели появиться `bratan.sqlite3`, `bratan.sqlite3-wal`, `bratan.sqlite3-shm`
   или `bratan.log` от первого запуска — сначала удали их, потом загрузи бэкап.
8. Нажми **Start**. В логе снова должно быть `Bratan ... is up`.
9. Отправь в чат `/revive`: пока бот стоял, прошло больше 36 часов, поэтому при первом
   старте Братан станет мёртвым (`dead=true`). После `/revive`: сытость 35, настроение 55,
   энергия 50, +15 XP.

### Обновления

Каждый `git push` в `main` автоматически передеплоит бота. Данные в `/data` при этом сохраняются.

## Вариант 2: VPS с Docker

Нужен любой Linux VPS (Timeweb Cloud, Beget, Selectel, Aeza и т.п.) с установленным Docker.

```bash
# на сервере
sudo mkdir -p /opt/bratan && cd /opt/bratan
git clone https://github.com/privatke/privatke.github.io.git .
# положи сюда .env (scp/rsync) и базу в bratan/data/bratan.sqlite3

docker compose up -d --build
docker compose logs -f bratan
```

В логе должно появиться `Bratan @bratan_kotoriba_bot is up`.
Состояние питомца хранится в `./bratan/data` и переживает перезапуск контейнера.
Обновление кода: `git pull && docker compose up -d --build`.

## Вариант 3: VPS с systemd (без Docker)

```bash
sudo useradd -r -m -d /opt/bratan -s /usr/sbin/nologin bratan
sudo mkdir -p /opt/bratan && cd /opt/bratan
sudo git clone https://github.com/privatke/privatke.github.io.git .
sudo cp bratan/.env.example .env   # вставь токен и ключ NVIDIA
# перенеси bratan/data/bratan.sqlite3

sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo chown -R bratan:bratan /opt/bratan

sudo cp bratan/deploy/bratan.service /etc/systemd/system/bratan.service
sudo systemctl daemon-reload
sudo systemctl enable --now bratan
sudo journalctl -u bratan -f
```

## Важно

- Не запускай одновременно локальную копию и копию на хостинге: Telegram вернёт `409 Conflict`.
- Токен и ключ NVIDIA храни только в переменных окружения хостинга, не коммить `.env`.
- Если FadeHost поменяет условия бесплатного тарифа — запасной вариант SillyDev
  (256 МБ RAM, 1 ГБ диска, 24/7, без карты) или дешёвый VPS.

## Другие варианты

- **Старый Android (Termux) / Raspberry Pi**: подойдёт, если есть свободное устройство,
  которое может быть постоянно включено; интернет и питание всё равно нужны.
- **GitHub Actions**: не подходит для постоянного polling (лимит времени job и риск дублей).
