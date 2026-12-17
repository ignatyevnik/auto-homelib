# ASKA Dedicated Server

Выделенный сервер ASKA запускается через Control Plane (`/apps/` → приложение
**ASKA Dedicated Server**) в контейнере-обёртке `aska-server-wrapper:local`
(Alpine + Wine 11, поверх `jimbit0/aska-dedicated-server:experimental`).
Обёртка добавляет supervisor, preflight, BepInEx 6 (Unity IL2CPP) и диагностику.

Пока контейнер `aska-server` запущен, **game mode** автоматически останавливает
все контейнеры, кроме дашборда (`homelib-nginx`) и socket-proxy панели. Когда
сервер остановлен — контейнеры возвращаются. Подробнее: [GAME-MODE.md](GAME-MODE.md).

На дашборде (`/`) появляется карточка запущенного сервера: имя (`New Journey`),
адрес и порт, имя хоста (`Malkav Home Server`), лимит игроков и состояние сессии.

## Установка и управление

1. Образ обёртки должен быть собран на хосте:
   `docker build -t aska-server-wrapper:local` в каталоге проекта `Aska_Server`
   (или загруженный `aska-server-wrapper.tar.gz`).
2. В Control Plane откройте `/apps/` → **Каталог** → **ASKA Dedicated Server** →
   **Установить**. Панель создаст контейнер `aska-server` из каталога
   (`control-plane/catalog/apps.json`) с меткой `homelab.game=true`.
3. Дальше — кнопки **Старт / Стоп / Рестарт** в карточке приложения или на
   вкладке «Контейнеры». Старт включает game mode, стоп — возвращает остальные
   контейнеры.
4. Автозапуск приложения из панели намеренно выключен (`autostart=0`), чтобы
   сервер не запускался сам при старте сервера.

Старый способ `docker-compose.aska.yml` / `make aska-up` оставлен как наследие
и не используется: рабочая конфигурация — приложение панели.

## Требования

- x86-64, 4+ ядра, 8 ГБ RAM, 2 ГБ+ диска;
- UDP-порты `27015` и `27016` (проброс на роутере/фаерволе, если играть снаружи);
- GSLT для App ID `1898300` — [steamcommunity.com/dev/managegameservers](https://steamcommunity.com/dev/managegameservers),
  хранится в `server.properties.docker.txt` (`authentication token`), не в git;
- `/dev/ntsync` (ядро 6.14+, `modprobe ntsync`); если устройства нет — уберите
  `devices` из `install` приложения в каталоге панели.

## Настройки

- **Игровые настройки** — в `server.properties.docker.txt`:
  `/mnt/hdd2/docker/aska/server/server.properties.docker.txt`
  (имя сервера, пароль, GSLT, seed, save id, автосейв, порты).
- Переменные окружения контейнера (не секреты) заданы в приложении каталога
  (`control-plane/catalog/apps.json`, `install.environment`): `ASKA_DISPLAY_NAME`,
  `ASKA_SERVER_NAME`, `ASKA_SAVE_ID`, `ASKA_MAX_PLAYERS`, `ASKA_AUTOSAVE_STYLE`,
  `BEPINEX_ENABLED=1`, `ASKA_CRASH_PATTERN=Crash!!!` и т.д.
  Они перезаписывают одноимённые ключи properties-файла при каждом старте.
  Токен намеренно не хранится в каталоге — он остаётся в properties-файле.
- После правки настроек — **Стоп → Старт** в панели (или перезапуск контейнера).

## Данные

```text
/mnt/hdd2/docker/aska/
├── server/             файлы игры (SteamCMD), логи, server.properties.docker.txt, BepInEx/
├── saves/              сейвы savegame_*, backups/, bepinex-quarantine/
└── bepinex-wrapper/    BepInEx-обёртка: bepinex.zip, plugins/, config/
```

Сейвы с Windows-сервера кладутся папками `savegame_*` в `saves/`; активный мир
задаётся `ASKA_SAVE_ID` (сейчас `bfdda_101226225350`, `New Journey`). Бэкапы
создаются при старте (`ASKA_SAVE_BACKUP=1`, хранится 3 последних).

## Моды BepInEx

Серверный билд ASKA — IL2CPP, поэтому используется **BepInEx 6 (IL2CPP)**.
Обёртка ставит его из `bepinex-wrapper/bepinex.zip` и монтирует плагины/конфиги
в `/aska-bepinex`:

- серверные моды (DLL с их папками) — `/mnt/hdd2/docker/aska/bepinex-wrapper/plugins/`;
- конфиги модов и `BepInEx.cfg` — `/mnt/hdd2/docker/aska/bepinex-wrapper/config/`.

Лог BepInEx: `/mnt/hdd2/docker/aska/server/BepInEx/LogOutput.log`. При старте
обёртка патчит `BepInEx.cfg`, отключая консольный логгер (иначе CoreCLR-консоль
под Wine роняет загрузку). Сейчас загружаются 27 плагинов (21 DLL).

## Логи и диагностика

```bash
docker logs -f aska-server
docker exec aska-server tail -f /home/steam/aska_server/logs/aska_game_output.log
docker exec aska-server tail -f /home/steam/aska_server/logs/wine_stdout.log
```

В панели `/apps/` приложение ASKA показывает состояние, кнопки управления и
общие логи через вкладку «Контейнеры».

## Известные особенности

- `PhotonCloudTimeout` / пересоздание сессии в логе игры — сетевая проблема
  Photon, не связана с модами и обёрткой;
- конфиг nginx (`nginx -s reload`) перезагружайте при поднятом стеке: во время
  игры апстримы остановлены и `nginx -t` падает на `host not found in upstream`;
- данные на HDD2 сохраняются при остановке контейнера; `docker compose down -v`
  и prune-команды не использовать.
