!!нужна доработка README.MD!!
# 📚 Offline Library Hub v3

Полностью автономная домашняя библиотека, оффлайн-карты, система задач и база знаний. Работает без интернета.

Fully autonomous home library, offline maps, task tracker and knowledge base. Works without internet.

---

## ⚠️ Disclaimer

### ENG
The project was created by AI. So do not judge me cruelly :)

This project was created to preserve some knowledge in case all the Internet will be shut down due to recent events in the World. Feel free to write some of the thoughts on this.

With limited resources, but full of enthusiasm, I would like to share this "attempt" to help secure yourself and have, at least, a possibility to find the information you need about medicine (first-aid), agriculture, fixing auto (but only popular in Russia and former soviet countries), school books and some other things.

The data is needed to be downloaded and moved to the target machine to deploy. It has offline maps for some regions of Russian Federation. If needed, I can correct the project later to manipulate different packages.

**Be aware, that is not an easy task, if you are not quite familiar with Linux, docker, nginx, bash or terminal.**

Most of the files contain tips or what is it about.

### RU
Данный проект был создан с помощью ИИ, так что не судите строго :)

Проект был создан с целью сохранить некоторые знания, в случае если интернет будет отключен из-за недавних событий в мире. Можете свободно писать свои мысли по этому поводу.

Полон энтузиазма, но с ограниченными ресурсами, я бы хотел поделиться "попыткой" обезопасить себя и, хотя бы иметь возможность найти информацию, которая нужна про медицину (оказание первой помощи), сельское хозяйство, ремонт автомобилей (но только популярные в России и бывших стран СССР), школьные учебники и некоторые другие вещи.

Данные необходимо скачать и перенести на машину, на которой будет развернут проект. Имеются оффлайн карты для некоторых регионов Российской Федерации. Также, если потребуется, я смогу скорректировать проект позже и управлять пакетами.

**Будьте внимательны, так как это может показаться нелегкой задачей, если вы не знакомы с такими вещами как Линукс, докер, сервер nginx, bash или терминал.**

Большинство файлов содержит подсказки и что они обозначают.

---

## ⚙️ Требования / Requirements

| Компонент | Минимум | Рекомендуется |
|-----------|---------|---------------|
| **CPU** | 2 ядра, x86_64 | 4+ ядра, AVX |
| **RAM** | 8 GB | 16 GB + ZRAM/Swap |
| **SSD (система)** | 120 GB | 240 GB → `/` (ОС + Docker) |
| **HDD1** | 100 GB | 250+ GB → `/mnt/hdd1` (книги, ZIM, музыка) |
| **HDD2** | 100 GB | 250+ GB → `/mnt/hdd2` (карты, БД, ИИ) |
| **GPU** | опционально | NVIDIA (для Ollama) |
| **ОС** | Ubuntu 22.04/24.04 | Ubuntu 24.04 Server (Minimal) |

---

## 🗂️ Стек сервисов

| Сервис | Назначение | Порт | Логин/Пароль |
|--------|-----------|------|--------------|
| **Nginx + Dashboard** | Веб-портал и реверс-прокси | **24** | — |
| **FileBrowser** | Файловый менеджер | 8082 | `admin / homelib2024` |
| **Calibre-Web** | Электронная библиотека | 8083 | `admin / admin123` |
| **Kiwix** | Офлайн-энциклопедия (Wikipedia) | 8084 | — |
| **TileServer-GL** | Офлайн-карты | 8085 | — |
| **CyberChef** | Анализ данных | 8087 | — |
| **Hardware API** | CPU/GPU/диски для дашборда | 8089 | — |
| **Navidrome** | Музыкальный сервер | 8090 | `admin / homelib2024` |
| **Open WebUI** | Веб-интерфейс для локального ИИ | 8091 | первый юзер = админ |
| **Glances** | Системный мониторинг | 61208 | — |
| **Ollama** | Локальный ИИ (API) | 11434 | — |

**Пароль требуется только для FileBrowser** (у него собственный вход). Остальные сервисы открыты в локальной сети.

---

## 🚀 Быстрый старт (первичная установка)

### 1. Установка Docker и зависимостей

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y docker.io docker-compose-plugin git curl wget make
sudo usermod -aG docker $USER
newgrp docker
```

### 2. Проверка UID/GID (должен быть 1000)

```bash
id -u   # Ожидается: 1000
id -g   # Ожидается: 1000
```

Если UID не 1000 — создайте пользователя:

```bash
sudo useradd -u 1000 -g 1000 -m -s /bin/bash homelab
sudo usermod -aG docker homelab
```

### 3. Клонирование репозитория

```bash
git clone https://github.com/ignatyevnik/auto-homelib.git
cd auto-homelib

# Локальные переменные (IP, пути). Файл .env не хранится в Git.
cp .env.example .env
nano .env
```

### 4. Монтирование дисков

```bash
# Проверить, что HDD видны
lsblk -f

# Смонтировать (замените /dev/sdb1 и /dev/sdc1 на свои)
sudo ./scripts/mount_hdd.sh

# Проверить
df -h | grep /mnt/hdd
```

### 5. Создание структуры каталогов

```bash
# Данные на HDD1
sudo mkdir -p /mnt/hdd1/docker/{books,kiwix,music,downloads}
sudo chown -R 1000:1000 /mnt/hdd1/docker

# Данные на HDD2
sudo mkdir -p /mnt/hdd2/docker/{trilium,filebrowser,maps,pmtiles,ollama,webui}
sudo chown -R 1000:1000 /mnt/hdd2/docker

# Локальные конфиги
mkdir -p ./nginx ./tileserver ./scripts ./calibre-web/config ./navidrome/data
```

### 6. Настройка доступа

Отдельный `.htpasswd` для nginx больше не нужен: авторизация осталась только у FileBrowser, у которого есть собственный вход.

```bash
# Логин/пароль FileBrowser задаются в .env
nano .env
# FILEBROWSER_USER=admin
# FILEBROWSER_PASSWORD=ваш_пароль
```

FileBrowser доступен и напрямую на `:8082`, и через nginx по `/files/` — в обоих случаях он показывает свою форму входа.

### 7. Настройка IP-адреса

IP нужен только для удобства (`make status`, подсказки), в конфигах nginx и дашборда он больше не захардкожен: дашборд строит ссылки от того адреса, по которому вы его открыли.

```bash
# Узнать текущий IP
ip addr show | grep "inet " | grep -v 127.0.0.1

# Указать в .env
nano .env
# SERVER_IP=192.168.1.46
```

### 8. Запуск всех сервисов

```bash
# Права на скрипты
chmod +x scripts/*.sh

# Запуск
docker compose up -d

# Проверка
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```

### 9. Запуск Kiwix (отдельно!)

Kiwix запускается **вручную**, вне `docker-compose.yml` (иначе ломает Nginx).

```bash
# Создать пустую библиотеку (если ещё нет)
cat > /mnt/hdd1/docker/kiwix/library.xml << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<library version="20110515">
</library>
EOF

# Запуск
docker rm -f homelib-kiwix 2>/dev/null
docker run -d \
  --name homelib-kiwix \
  -p 8084:8080 \
  -v /mnt/hdd1/docker/kiwix:/data \
  --restart unless-stopped \
  ghcr.io/kiwix/kiwix-tools:latest \
  kiwix-serve --port=8080 --nolibrarybutton --library /data/library.xml
```

### 10. Hardware API (systemd-сервис)

Скрипт и unit-файл лежат в репозитории: [`scripts/hardware-api.py`](scripts/hardware-api.py) и [`scripts/hardware-api.service`](scripts/hardware-api.service). API отдаёт модель CPU, загрузку/память/температуру GPU через `nvidia-smi` и заполненность дисков.

```bash
sudo mkdir -p /opt/homelab
sudo cp scripts/hardware-api.py /opt/homelab/hardware-api.py
sudo cp scripts/hardware-api.service /etc/systemd/system/hardware-api.service

# Если ваше имя пользователя не malkavlib — поправьте User= в unit-файле:
# sudo nano /etc/systemd/system/hardware-api.service

sudo systemctl daemon-reload
sudo systemctl enable --now hardware-api
curl http://localhost:8089/api/health
curl http://localhost:8089/api/hardware
```

Если сервис уже был установлен старой версией — просто замените файл и перезапустите:

```bash
sudo cp scripts/hardware-api.py /opt/homelab/hardware-api.py
sudo systemctl restart hardware-api
```

### 11. Проверка доступа

```bash
# Дашборд
curl -I http://localhost:24/

# Все контейнеры
docker ps

# Kiwix
curl -I http://localhost:8084/

# Hardware API
curl http://localhost:8089/api/hardware
```

Откройте в браузере: **`http://192.168.1.46:24/`**

---

## 🔄 Обновление системы

### Обновить образы контейнеров

```bash
cd ~/auto-homelib
docker compose pull
docker compose up -d
docker image prune -f
```

### Обновить Kiwix (отдельно)

```bash
docker pull ghcr.io/kiwix/kiwix-tools:latest
docker rm -f homelib-kiwix
# Запустить заново командой из раздела «Быстрый старт», п.9
```

### Обновить конфиги (из Git)

```bash
cd ~/auto-homelib
git pull origin main

# Если были локальные изменения — сохранить в стэш
git stash
git pull
git stash pop

# Перезапустить (--remove-orphans уберёт контейнеры удалённых сервисов)
docker compose up -d --remove-orphans
docker exec homelib-nginx nginx -t && docker exec homelib-nginx nginx -s reload
```

### Обновление с v3.1 до v3.2 (важно: диски и Kanboard)

В v3.2 удалён Kanboard и внешний basic-auth. Данные на дисках при этом не удаляются.

```bash
cd ~/auto-homelib

# 1. Бэкап конфигов и маленьких БД (на всякий случай)
tar -czf ~/homelab-pre-v32-$(date +%Y%m%d).tar.gz \
  nginx tileserver docker-compose.yml .env

# 2. Остановить Kanboard и сохранить его данные (каталог не удаляем)
docker stop homelib-kanboard 2>/dev/null || true
sudo tar -czf ~/kanboard-backup-$(date +%Y%m%d).tar.gz -C /mnt/hdd2/docker kanboard
ls -la /mnt/hdd2/docker/kanboard /mnt/hdd2/docker/maps /mnt/hdd2/docker/pmtiles

# 3. Если в /mnt/hdd2/docker/maps были свои config.json/styles —
#    они остаются на месте, но TileServer теперь читает ./tileserver/.
#    Перенесите ручные правки в ./tileserver/ или сделайте копию:
sudo cp -a /mnt/hdd2/docker/maps/config.json /mnt/hdd2/docker/maps/config.json.bak 2>/dev/null || true
sudo cp -a /mnt/hdd2/docker/maps/styles /mnt/hdd2/docker/maps/styles.bak 2>/dev/null || true

# 4. Поднять стек и убрать осиротевший контейнер Kanboard
docker compose up -d --remove-orphans
# конфиг/стиль карт подхватятся после перезапуска контейнера
docker compose restart tileserver nginx

# 5. Проверить, что данные на месте и карты живы
docker compose ps
ls -la /mnt/hdd2/docker/kanboard
bash scripts/maps-doctor.sh
```

Важно:

- **Не выполняйте** `docker compose down -v`: это не нужно и может удалить именованные тома.
- `/mnt/hdd2/docker/kanboard` остаётся нетронутым. Когда доска точно не понадобится — удалите каталог вручную после бэкапа.
- Пароль теперь только у FileBrowser. Если вы меняли пароль в `.env`, это влияет на создание новой базы; у существующей базы пароль меняется в UI FileBrowser.
- Карты: большие архивы остаются на HDD2 (`/mnt/hdd2/docker/pmtiles`), конфиг и стиль читаются из репозитория (системный диск) и монтируются в `/config`, поэтому данные HDD2 не перезаписываются.

### Обновить систему (Ubuntu)

```bash
sudo apt update && sudo apt upgrade -y
sudo apt autoremove -y
```

---

## 📚 Пополнение библиотеки

### 📖 Книги для Calibre-Web

**Способ 1: Веб-интерфейс (рекомендуется)**

1. Откройте `http://192.168.1.46:8083/`
2. Войдите: `admin / admin123`
3. **Admin → Feature Configuration** → включить **«Enable Uploading»**
4. На главной странице — кнопка **Upload** → загрузить DJVU/FB2/EPUB/PDF

**Способ 2: Через файловую систему**

```bash
# Скопировать книги
cp /путь/к/книгам/*.fb2 /mnt/hdd1/docker/books/
cp /путь/к/книгам/*.djvu /mnt/hdd1/docker/books/

# Права
sudo chown -R 1000:1000 /mnt/hdd1/docker/books/

# Перезапустить Calibre-Web для индексации
docker restart homelib-calibre
```

**Способ 3: Импорт через CLI (если установлен мод universal-calibre)**

```bash
docker exec homelib-calibre calibredb add /books/*.fb2 --with-library /books -r
```

**Где брать книги:**
- `https://archive.org/details/ussr_education` — советские учебники
- `https://libgen.is/` — техническая литература
- `https://flibusta.site/` — художественная литература
- `http://sheba.spb.ru/shkola/` — школьная программа

### 🌍 ZIM-файлы для Kiwix

```bash
# Скачать ZIM (пример: Wikipedia RU)
cd /mnt/hdd1/downloads
wget http://iso.nl.netbsd.org/kiwix/zim/wikipedia/wikipedia_ru_all_maxi_2024-01.zim
# или с зеркала:
# wget https://mirrors.dotsrc.org/kiwix/zim/wikipedia/wikipedia_ru_all_maxi_2024-01.zim

# Переместить в папку Kiwix
mv *.zim /mnt/hdd1/docker/kiwix/
sudo chown -R 1000:1000 /mnt/hdd1/docker/kiwix/

# Обновить library.xml
cat > /mnt/hdd1/docker/kiwix/library.xml << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<library version="20110515">
  <book id="wikipedia_ru" path="/data/wikipedia_ru_all_maxi_2024-01.zim" title="Wikipedia RU"></book>
</library>
EOF

# Перезапустить Kiwix
docker restart homelib-kiwix
```

**Где брать ZIM:**
- `http://iso.nl.netbsd.org/kiwix/zim/` — зеркало NLUUG
- `https://mirrors.dotsrc.org/kiwix/zim/` — зеркало dotsrc
- `https://library.kiwix.org/` — каталог (только просмотр)

### 🎵 Музыка для Navidrome

```bash
# Скопировать музыку
cp -r /путь/к/музыке/* /mnt/hdd1/docker/music/
sudo chown -R 1000:1000 /mnt/hdd1/docker/music/

# Перезапустить для сканирования
docker restart homelib-music
```

Форматы: MP3, FLAC, AAC, OPUS, OGG.

### 🗺️ Карты для TileServer

Полный разбор — в отдельном документе: **[MAPS.md](MAPS.md)**. Там причины прошлой неудачи, диагностика, MBTiles и PMTiles, шрифты и частые ошибки.

Короткая версия:

```bash
# 1. Положить архив карты (имя должно совпадать с tileserver/config.json)
sudo mv northwestern.mbtiles /mnt/hdd2/docker/pmtiles/
sudo chown 1000:1000 /mnt/hdd2/docker/pmtiles/northwestern.mbtiles

# 2. Конфиг и стиль уже в репозитории:
#    tileserver/config.json
#    tileserver/styles/northwestern/style.json

# 3. Перезапустить
docker compose up -d tileserver nginx
docker compose restart tileserver

# 4. Проверить
bash scripts/maps-doctor.sh
curl -sI http://127.0.0.1:24/maps/styles/northwestern/style.json
```

Что важно знать:

- `tileserver/config.json` **монтируется** в контейнер как `/config/config.json` (раньше он вообще не монтировался — из-за этого карта не работала).
- `.mbtiles` / `.pmtiles` лежат в `/mnt/hdd2/docker/pmtiles/` и видны контейнеру как `/data/mbtiles/`.
- TileServer-GL 5 умеет и MBTiles, и PMTiles. Для PMTiles достаточно заменить в конфиге `mbtiles` на `pmtiles` — см. MAPS.md.
- Подписи работают офлайн: шрифты `Noto Sans Regular` берутся из образа, скачивать ничего не нужно.

**Где брать карты:**
- `https://download.geofabrik.de/russia/` — OSM PBF по регионам (собрать через tilemaker)
- `https://maps.protomaps.com/builds/` — готовые PMTiles
- `https://data.maptiler.com/` — MBTiles (платно)

### 📷 Фотографии (Immich, опционально)

Да, фотобиблиотеку можно поставить. Для домашнего сервера удобнее всего **Immich**: мобильная автозагрузка, лица, поиск, альбомы. Он вынесен в отдельный стек и не запускается вместе с основным:

```bash
cp .env.immich.example .env.immich
nano .env.immich

docker compose --env-file .env.immich -f docker-compose.photos.yml up -d
```

Оригиналы — на HDD1 (`/mnt/hdd1/docker/photos`), база — на HDD2. Подробности, ресурсы, бэкап и ограничения: [PHOTOS.md](PHOTOS.md).

### 🎓 DevAcademy (офлайн-курсы)

```bash
# Сборка
git clone https://github.com/ignatyevnik/DevAcademy.git
cd DevAcademy
npm install
npm run build

# Разместить в Nginx
sudo mkdir -p /mnt/hdd2/docker/devacademy
sudo cp -r dist/* /mnt/hdd2/docker/devacademy/
sudo chown -R 1000:1000 /mnt/hdd2/docker/devacademy/
```

Добавить в `nginx.conf`:
```nginx
location /devacademy/ {
    alias /usr/share/nginx/html/devacademy/;
    try_files $uri $uri/ /devacademy/index.html;
}
```

Добавить volume в `docker-compose.yml` для `nginx`:
```yaml
- /mnt/hdd2/docker/devacademy:/usr/share/nginx/html/devacademy:ro
```

```bash
docker compose restart nginx
```

---

## 🤖 Локальный ИИ (Ollama + Open WebUI)

### Установка NVIDIA (если есть GPU)

```bash
# Драйвер
sudo apt install -y ubuntu-drivers-common
sudo ubuntu-drivers devices | grep recommended
sudo apt install -y nvidia-driver-580
sudo reboot

# После перезагрузки — проверить
nvidia-smi

# NVIDIA Container Toolkit
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | \
  sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] \
  https://nvidia.github.io/libnvidia-container/stable/deb/amd64 /" | \
  sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt update && sudo apt install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

# Проверка
docker run --rm --runtime=nvidia nvidia/cuda:12.0-base nvidia-smi
```

### Загрузка моделей

```bash
# Рекомендованные для 4 GB VRAM
docker exec homelib-ollama ollama pull qwen2.5:3b
docker exec homelib-ollama ollama pull llama3.2:3b
docker exec homelib-ollama ollama pull phi3:mini
docker exec homelib-ollama ollama pull deepseek-r1:1.5b
docker exec homelib-ollama ollama pull tinyllama:1.1b

# Список загруженных моделей
docker exec homelib-ollama ollama list

# Удалить модель
docker exec homelib-ollama ollama rm <название>

# Проверить, что GPU виден
docker exec homelib-ollama nvidia-smi
```

### Использование

**Веб-интерфейс:** `http://192.168.1.46:8091/`  
**API:**
```bash
curl http://192.168.1.46:11434/api/generate -d '{
  "model": "qwen2.5:3b",
  "prompt": "Привет!",
  "stream": false
}'
```

---

## 📝 Работа с сервисами

### Trilium (заметки)

- Иерархия: дневник, проекты, ссылки
- Прокси: `http://192.168.1.46:24/notes/`
- Импорт/экспорт: **Settings → Backup**

### FileBrowser (файлы)

- Два корня: `/srv/hdd1` и `/srv/hdd2`
- Загрузка, скачивание, редактирование
- Прямой доступ: `http://192.168.1.46:8082/`

### CyberChef (данные)

- 300+ операций: Base64, Hex, JSON, AES, Gzip
- Прямой доступ: `http://192.168.1.46:8087/`

---

## 🔧 Управление контейнерами

```bash
# Все сервисы
docker compose up -d                    # запустить
docker compose down                     # остановить
docker compose restart                  # перезапустить
docker compose logs -f <сервис>         # логи
docker compose ps                       # статус
docker compose pull                     # обновить образы

# Отдельный сервис
docker compose up -d <сервис>
docker compose down <сервис>
docker compose restart <сервис>
docker logs homelib-<сервис> --tail 30

# Kiwix (отдельно)
docker restart homelib-kiwix
docker logs homelib-kiwix --tail 30
```

### Проверка конфигурации Nginx

```bash
docker exec homelib-nginx nginx -t
docker exec homelib-nginx nginx -s reload
```

### Автозапуск при загрузке системы

У всех сервисов уже есть `restart: unless-stopped`, но одного этого мало: если контейнер был удалён или стек не поднимался после переустановки, Docker его не создаст. Добавлен systemd-юнит, который при загрузке делает `docker compose up -d`:

```bash
make boot-enable
```

Что он делает:

- включает Docker в автозапуск (`systemctl enable docker`);
- ставит `/etc/systemd/system/homelib.service`;
- при старте проверяет, что `/mnt/hdd1` и `/mnt/hdd2` **смонтированы** — чтобы Docker не создал пустые каталоги на системном диске;
- ставит drop-in для Docker, который заставляет демон ждать монтирования HDD до старта контейнеров;
- поднимает основной compose-стек;
- пытается стартовать `homelib-kiwix`, если контейнер существует;
- запускает Immich, если рядом есть `.env.immich`.

Проверка:

```bash
systemctl status homelib.service
journalctl -u homelib.service -n 50 --no-pager
```

Если репозиторий лежит не в `/home/malkavlib/auto-homelib`, поправьте `WorkingDirectory` в юните:

```bash
sudo nano /etc/systemd/system/homelib.service
sudo systemctl daemon-reload
sudo systemctl restart homelib.service
```

**Важно: HDD должны монтироваться при загрузке через `/etc/fstab`.** Если они монтируются вручную скриптом, после перезагрузки юнит остановится на проверке `mountpoint`, и контейнеры не увидят данные. Пример:

```bash
sudo blkid /dev/sdb1 /dev/sdc1
```

Добавить в `/etc/fstab` (UUID и файловую систему подставьте свои):

```fstab
UUID=xxxx-xxxx  /mnt/hdd1  ext4  defaults,nofail  0  2
UUID=yyyy-yyyy  /mnt/hdd2  ext4  defaults,nofail  0  2
```

```bash
sudo systemctl daemon-reload
sudo mount -a
mountpoint /mnt/hdd1 && mountpoint /mnt/hdd2
```

Отключить автозапуск:

```bash
sudo systemctl disable homelib.service
```

---

## 💾 Резервное копирование

### Бэкап конфигов

```bash
cd ~
tar -czf homelab-config-$(date +%Y%m%d).tar.gz \
  auto-homelib/nginx \
  auto-homelib/tileserver \
  auto-homelib/docker-compose.yml \
  auto-homelib/.env \
  /opt/homelab/
```

### Бэкап данных

```bash
# HDD1 (книги, ZIM, музыка)
sudo tar -czf hdd1-backup-$(date +%Y%m%d).tar.gz -C /mnt/hdd1/docker \
  books kiwix music

# HDD2 (карты, БД, модели ИИ)
sudo tar -czf hdd2-backup-$(date +%Y%m%d).tar.gz -C /mnt/hdd2/docker \
  trilium filebrowser maps
```

### Восстановление

```bash
# Распаковать конфиги
tar -xzf homelab-config-YYYYMMDD.tar.gz -C ~/

# Распаковать данные
sudo tar -xzf hdd1-backup-YYYYMMDD.tar.gz -C /mnt/hdd1/docker
sudo chown -R 1000:1000 /mnt/hdd1/docker

# Запустить
cd ~/auto-homelib
docker compose up -d
```

### Автоматический бэкап (cron)

```bash
sudo tee /etc/cron.d/homelab-backup > /dev/null << 'EOF'
0 3 * * 0 malkavlib cd /home/malkavlib && tar -czf /mnt/hdd2/backup/homelab-config-$(date +\%Y\%m\%d).tar.gz auto-homelib/nginx auto-homelib/tileserver auto-homelib/docker-compose.yml
EOF
```

---

## 🆘 Диагностика и решение проблем

### Проверка портов

```bash
sudo ss -tlnp | grep -E ':(24|8082|8083|8084|8085|8087|8089|8090|8091|61208|11434)'
```

### Проверка Docker-сети

```bash
docker network inspect homelib-net | grep -E "Name|IPv4Address"
```

### Проверка доступа к сервисам

```bash
for port in 24 8082 8083 8084 8085 8087 8089 8090 8091 61208; do
  echo -n "Port $port: "
  curl -s -o /dev/null -w "%{http_code}\n" --max-time 2 http://localhost:$port/ 2>/dev/null || echo "FAIL"
done
```

### Частые проблемы

| Симптом | Причина | Решение |
|---------|---------|---------|
| FileBrowser требует вход | Это единственный сервис с паролем | Логин/пароль задаются в `.env` (`FILEBROWSER_USER` / `FILEBROWSER_PASSWORD`) |
| `SSL received a record that exceeded...` | Браузер форсирует HTTPS | Ввести явно `http://IP:24/` или очистить HSTS в браузере |
| `TileServer //_root` ошибка | Комментарии `//` в JSON | Убрать комментарии из `config.json` |
| `Ollama unknown runtime: nvidia` | NVIDIA Toolkit не настроен | `sudo nvidia-ctk runtime configure --runtime=docker` + `systemctl restart docker` |
| `Driver/library version mismatch` | Драйвер обновлён, модуль старый | **Перезагрузить сервер** (`sudo reboot`) |
| `Nginx host not found in upstream` | Контейнер не запущен или не в сети | `docker compose up -d` |
| `location directive not allowed here` | Секция `location` вне блока `server` | Проверить скобки в `nginx.conf` |
| `maplibre-gl.js 404` | Файл не смонтирован в `/usr/share/nginx/html/libs/` | Проверить `./nginx/libs:/usr/share/nginx/html/libs:ro` в compose и `curl -I /libs/maplibre/maplibre-gl.js` |
| Карта пустая, в консоли 404 на `style.json` | Нет стиля или неверный id | `curl -s http://127.0.0.1:24/maps/styles.json`; сверить `config.styles` |
| Карта пустая, 404 на `/data/...` или `/fonts/...` | nginx не проксирует корневые пути TileServer | Обновить `nginx.conf` (location `/data/`, `/fonts/`, `/styles/`) и перезапустить nginx |
| `Serving raw data only` в логах TileServer | Нет подходящего стиля для этих тайлов | Свой `style.json` + запись в `config.styles`; см. MAPS.md |
| `Downloading sample data` в логах TileServer | TileServer не нашёл файл карты | Файл в `/mnt/hdd2/docker/pmtiles/`, имя совпадает с `config.data` |
| Нет подписей на карте | Не найдены глифы шрифта | Проверить `curl /fonts/Noto%20Sans%20Regular/0-255.pbf`; см. MAPS.md |
| `address already in use` (порт) | Процесс занял порт | `sudo lsof -i :PORT` → `sudo kill -9 PID` |
| `/tmp заполнен 100%` | Мусор от Docker/системы | `sudo rm -rf /tmp/*` + `systemctl restart docker` |
| `No space left on device` | Диск заполнен | `docker system prune -af` + очистка логов |

### Логи проблемных сервисов

```bash
docker logs homelib-nginx --tail 50
docker logs homelib-tileserver --tail 50
docker logs homelib-ollama --tail 50
docker logs homelib-kiwix --tail 50
sudo journalctl -u hardware-api -n 30
```

### Проверка GPU

```bash
# На хосте
nvidia-smi

# В контейнере Ollama
docker exec homelib-ollama nvidia-smi

# Тест через CUDA-контейнер
docker run --rm --runtime=nvidia nvidia/cuda:12.0-base nvidia-smi
```

### Полный сброс

```bash
# Остановить всё
docker compose down
docker rm -f homelib-kiwix 2>/dev/null

# Очистить неиспользуемые образы/сети (НЕ трогает данные на HDD)
docker system prune -af
# ВНИМАНИЕ: не запускайте docker volume prune -f —
# это может затронуть именованные тома стека.

# Перезапустить (уберёт осиротевшие контейнеры)
docker compose up -d --remove-orphans

# Kiwix — отдельно (см. раздел «Быстрый старт», п.9)
```

---

## 🌐 Доступ ко всем сервисам

| Сервис | URL |
|--------|-----|
| **Дашборд** | `http://192.168.1.46:24/` |
| **FileBrowser** | `http://192.168.1.46:8082/` |
| **Calibre-Web** | `http://192.168.1.46:8083/` |
| **Kiwix** | `http://192.168.1.46:8084/` |
| **TileServer** | `http://192.168.1.46:8085/` |
| **CyberChef** | `http://192.168.1.46:8087/` |
| **Hardware API** | `http://192.168.1.46:8089/api/hardware` |
| **Navidrome** | `http://192.168.1.46:8090/` |
| **Open WebUI** | `http://192.168.1.46:8091/` |
| **Glances** | `http://192.168.1.46:61208/` |
| **Ollama API** | `http://192.168.1.46:11434/` |
| **Trilium** | `http://192.168.1.46:24/notes/` |
| **DevAcademy** | `http://192.168.1.46:24/devacademy/` |
| **Photos (Immich, опционально)** | `http://192.168.1.46:2283/` |

### 🎨 Темы дашборда

В шапке дашборда есть три кнопки переключения стиля:

1. **Keenetic** — тёмная тема в духе Keenetic/Netcraze: тёмно-синие карточки, синий акцент, скругления; не бьёт по глазам ночью.
2. **Mechanicus** — Warhammer 40k, Adeptus Mechanicus: тёмный фон, красный/латунный акцент, шестерни и свечение.
3. **Matrix** — чёрный терминал с зелёным неоном и сканлайнами.

Выбор сохраняется в `localStorage` браузера (`homelab-theme`) и не сбрасывается при перезагрузке. На телефоне тема переключается отдельной строкой из трёх кнопок, шрифты и сетка карточек адаптируются под ширину экрана.

### 📊 Мониторинг CPU / GPU / RAM / дисков

- CPU, RAM, LOAD и uptime берутся из Glances (`/api/glances/...`).
- GPU (загрузка, VRAM, температура) и заполненность `/`, `/mnt/hdd1`, `/mnt/hdd2` — из `hardware-api` на хосте (`:8089`).
- Если GPU показывает `—`, проверьте `nvidia-smi` на хосте и что `hardware-api` обновлён/перезапущен:

```bash
nvidia-smi
sudo systemctl status hardware-api
curl -s http://localhost:8089/api/hardware
```

Установка/обновление API:

```bash
make hardware-api
```

---

## 🔑 Учётные данные

| Сервис | Логин | Пароль | Примечание |
|--------|-------|--------|------------|
| **FileBrowser** | `admin` | `homelib2024` | Единственный обязательный вход; меняется в `.env` или в UI |
| Calibre-Web | `admin` | `admin123` | Собственный вход приложения |
| Navidrome | `admin` | `homelib2024` | Собственный вход приложения |
| Trilium | `admin` | `homelib2024` | Собственный вход приложения |
| Open WebUI | *(регистрация)* | *(свой)* | Первый пользователь = админ |

Внешнего basic-auth у nginx больше нет: дашборд, карты, книги, Glances и остальные открыты в локальной сети. Пароль остался только у FileBrowser.

У Calibre-Web, Navidrome, Trilium и Open WebUI остаются их собственные аккаунты — это не nginx, а внутренняя авторизация приложений. При желании она отключается в настройках соответствующего приложения.

**Сменить дефолтные пароли после первого запуска!**

### Безопасность и гигиена репозитория

В репозитории исторически лежали runtime-данные и секреты. Это стоит почистить один раз:

```bash
# 38 МБ кеша обложек и navidrome.db не должны быть в Git
git rm -r --cached navidrome/data
# локальные переменные — тоже не для Git
git rm --cached .env
git commit -m "Remove runtime data and local secrets from Git"
```

После этого `.env` создаётся из примера:

```bash
cp .env.example .env
nano .env    # SERVER_IP и FILEBROWSER_PASSWORD
```

Пароль FileBrowser меняется в его веб-интерфейсе (**Settings → Users**) или через переменные `.env` при первом создании базы.

> Удаление из текущего коммита не стирает секреты из истории Git. Если репозиторий публичный — смените пароли; при необходимости почистите историю `git filter-repo`.

---

## 📋 Полезные ссылки

- **Репозиторий:** `https://github.com/ignatyevnik/auto-homelib`
- **DevAcademy:** `https://github.com/ignatyevnik/DevAcademy`
- **Kiwix-зеркала:**
  - `http://iso.nl.netbsd.org/kiwix/zim/`
  - `https://mirrors.dotsrc.org/kiwix/zim/`
- **OSM-данные:** `https://download.geofabrik.de/russia/`
- **Protomaps:** `https://maps.protomaps.com/builds/`
- **Книги:** `https://archive.org/`, `https://libgen.is/`
- **Шрифты для карт:** `https://fonts.openmaptiles.org/`
- **Docker Hub:** `https://hub.docker.com/`
- **Navidrome-клиенты:** DSub (Android), play:Sub (iOS), Ultrasonic

---

## 📝 Changelog (значимые изменения)

- **v3.5** — Автозапуск стека при загрузке: `homelib.service`, проверка mountpoint HDD, старт Kiwix/Immich
- **v3.4** — Keenetic-тема стала тёмной; мониторинг CPU/GPU/RAM/LOAD и заполненности дисков на дашборде
- **v3.4** — `hardware-api` отдаёт GPU (`nvidia-smi`) и диски; `scripts/hardware-api.py` + systemd unit
- **v3.4** — Опциональный стек Immich для фотографий (`docker-compose.photos.yml`, `PHOTOS.md`)
- **v3.3** — Три темы дашборда (Keenetic / Adeptus Mechanicus / Matrix) с переключателем в шапке и сохранением выбора
- **v3.3** — Адаптивка: нормальные размеры шрифтов и сетки на телефоне, перенос шапки, touch-friendly кнопки, карта высотой от viewport
- **v3.2** — Убран Kanboard (данные на `/mnt/hdd2/docker/kanboard` не удаляются, сервис просто отключён)
- **v3.2** — Внешний basic-auth nginx убран; пароль остался только у FileBrowser (свой вход)
- **v3.2** — Карты: конфиг и стиль монтируются из репозитория, архивы остаются на HDD2 (`/mnt/hdd2/docker/{maps,pmtiles}`)
- **v3.1** — Починены оффлайн-карты: порт TileServer 8085, стиль и шрифты офлайн, nginx проксирует `/maps/`, `/data/`, `/fonts/`, `/styles/`; добавлены `MAPS.md` и `scripts/maps-doctor.sh`
- **v3.1** — Дашборд без захардкоженных IP, относительный URL карты, корректный resize при сворачивании, статус загрузки карты
- **v3.1** — Ротация логов Docker, healthcheck nginx, gzip и кеш статики; убраны дубликаты MapLibre и мёртвый `nginx-pmtiles`
- **v3.1** — Гигиена репозитория: runtime-данные Navidrome и секреты больше не должны попадать в Git (`.gitignore`, `.env.example`)
- **v3.0** — Переход на Ubuntu Server, Docker Compose v3, добавлены Ollama/Open WebUI/Navidrome/Hardware API
- **v3.0** — Дашборд с двумя темами (Default / Warhammer 40k), локализация RU/EN, сворачиваемая карта
- **v3.0** — Kiwix вынесен из `docker-compose.yml` (запускается отдельно)
- **v3.0** — TileServer переведён на MBTiles с векторными тайлами Северо-Западного региона
- **v2.0** — Добавлены CyberChef, Glances, Trilium, Kanboard, FileBrowser
- **v1.0** — Базовый Nginx + Kiwix + Calibre-Web

---

## 📄 Лицензия

Проект распространяется «как есть», без гарантий. Используйте на свой страх и риск.

Данные (книги, энциклопедии, карты) — из открытых источников (OpenStreetMap, Internet Archive, Kiwix). Соблюдайте лицензии источников.

---

**Автор:** [@ignatyevnik](https://github.com/ignatyevnik)  
**Обновлено:** декабрь 2026  
**Версия:** v3.5
