# ============================================================================
# HomeLab — управление стеком
# Использование: make help
# ============================================================================

# .env читает Docker Compose; Make не парсит его, чтобы не падать на inline-комментариях.
# SERVER_IP можно переопределить: make test-network SERVER_IP=192.168.1.94

COMPOSE      ?= docker compose
SERVER_IP    ?= 192.168.1.94
WEB_PORT     ?= 24
SERVICE      ?=
PHOTOS_COMPOSE = $(COMPOSE) --env-file .env.immich -f docker-compose.photos.yml
PENPOT_COMPOSE = $(COMPOSE) --env-file .env.penpot -f docker-compose.penpot.yml
ASKA_COMPOSE   = $(COMPOSE) --env-file .env.aska -f docker-compose.aska.yml

.PHONY: help install start stop restart logs status fix-perms test-network \
        maps-doctor maps-status pmtiles-info hardware-api boot-enable photos-up photos-down photos-logs \
        penpot-up penpot-down penpot-logs penpot-status \
        aska-up aska-down aska-logs aska-status game-mode game-on game-off game-status \
        calibre-autoadd clean

help:
	@echo "HomeLab — команды управления"
	@echo "============================"
	@echo "  make install       первичная установка (диски, права, запуск)"
	@echo "  make start         запустить все сервисы"
	@echo "  make stop          остановить все сервисы"
	@echo "  make restart       перезапустить все сервисы"
	@echo "  make logs          логи (SERVICE=nginx — только один сервис)"
	@echo "  make status        статус контейнеров и дисков"
	@echo "  make fix-perms     исправить права на /mnt/hdd1 и /mnt/hdd2"
	@echo "  make test-network  проверить доступность порта $(WEB_PORT)"
	@echo "  make maps-doctor   диагностика оффлайн-карт"
	@echo "  make maps-status   быстрый статус TileServer и стиля"
	@echo "  make pmtiles-info  схема PMTiles (FILE=/path/file.pmtiles)"
	@echo "  make hardware-api  установить/обновить hardware-api (CPU/GPU/диски)"
	@echo "  make boot-enable   автозапуск стека при загрузке системы"
	@echo "  make photos-up     запустить Immich (нужен .env.immich)"
	@echo "  make photos-down   остановить Immich"
	@echo "  make photos-logs   логи Immich"
	@echo "  make penpot-up     запустить Penpot (нужен .env.penpot)"
	@echo "  make penpot-down   остановить Penpot"
	@echo "  make penpot-logs   логи Penpot"
	@echo "  make penpot-status статус Penpot"
	@echo "  make aska-up       запустить ASKA dedicated server (нужен .env.aska)"
	@echo "  make aska-down     остановить ASKA"
	@echo "  make aska-logs     логи ASKA"
	@echo "  make aska-status   статус ASKA и последние строки игрового лога"
	@echo "  make game-mode     поставить watcher игрового режима (systemd)"
	@echo "  make game-on       принудительно остановить лишние контейнеры"
	@echo "  make game-off      вернуть контейнеры и снять ручной режим"
	@echo "  make game-status   что сейчас с игровым режимом"
	@echo "  make calibre-autoadd  установить автоимпорт книг (systemd timer, каждые 5 минут)"
	@echo "  make clean         очистить неиспользуемые образы Docker"
	@echo ""
	@echo "Примеры:"
	@echo "  make logs SERVICE=tileserver"
	@echo "  make maps-doctor"

install:
	@echo "== Установка HomeLab =="
	@chmod +x scripts/*.sh
	@./scripts/mount_hdd.sh
	@./scripts/fix_permissions.sh
	@$(COMPOSE) up -d --remove-orphans
	@echo ""
	@echo "Готово. Откройте: http://$(SERVER_IP):$(WEB_PORT)/"
	@$(MAKE) test-network

start:
	@$(COMPOSE) up -d --remove-orphans
	@echo "Сервисы запущены."

stop:
	@$(COMPOSE) down
	@echo "Сервисы остановлены."

restart:
	@$(COMPOSE) down
	@$(COMPOSE) up -d --remove-orphans
	@echo "Сервисы перезапущены."

logs:
	@$(COMPOSE) logs -f --tail=100 $(SERVICE)

status:
	@echo "== Контейнеры =="
	@$(COMPOSE) ps
	@echo ""
	@echo "== Диски =="
	@df -h | grep -E "Filesystem|/mnt/hdd" || true
	@echo ""
	@echo "== Порт $(WEB_PORT) =="
	@ss -tlnp 2>/dev/null | grep ":$(WEB_PORT)" || echo "порт $(WEB_PORT) не слушается"

fix-perms:
	@./scripts/fix_permissions.sh

test-network:
	@echo "== Проверка сети =="
	@printf "localhost:%s -> " "$(WEB_PORT)"; \
		curl -s -o /dev/null -w "%{http_code}\n" --max-time 3 "http://localhost:$(WEB_PORT)/healthz" || echo "нет соединения"
	@printf "%s:%s -> " "$(SERVER_IP)" "$(WEB_PORT)"; \
		curl -s -o /dev/null -w "%{http_code}\n" --max-time 3 "http://$(SERVER_IP):$(WEB_PORT)/healthz" || echo "нет соединения"

maps-doctor:
	@bash ./scripts/maps-doctor.sh

pmtiles-info:
	@test -n "$(FILE)" || (echo "Укажите файл: make pmtiles-info FILE=/mnt/hdd2/docker/pmtiles/russia.pmtiles"; exit 1)
	@python3 scripts/pmtiles-info.py "$(FILE)"

maps-status:
	@echo "== TileServer =="
	@$(COMPOSE) ps tileserver nginx 2>/dev/null || true
	@echo ""
	@printf "health:      "; curl -s -o /dev/null -w "%{http_code}\n" --max-time 3 "http://localhost:$(WEB_PORT)/maps/health" || true
	@printf "styles.json: "; curl -s -o /dev/null -w "%{http_code}\n" --max-time 3 "http://localhost:$(WEB_PORT)/maps/styles.json" || true
	@printf "style:       "; curl -s -o /dev/null -w "%{http_code}\n" --max-time 3 "http://localhost:$(WEB_PORT)/maps/styles/northwestern/style.json" || true
	@printf "tilejson:    "; curl -s -o /dev/null -w "%{http_code}\n" --max-time 3 "http://localhost:$(WEB_PORT)/data/northwestern.json" || true
	@echo ""
	@docker logs homelib-tileserver --tail 20 2>&1 | tail -20 || true

hardware-api:
	@echo "== hardware-api =="
	@sudo mkdir -p /opt/homelab
	@sudo cp scripts/hardware-api.py /opt/homelab/hardware-api.py
	@sudo cp scripts/hardware-api.service /etc/systemd/system/hardware-api.service
	@sudo systemctl daemon-reload
	@sudo systemctl enable --now hardware-api
	@sudo systemctl restart hardware-api
	@curl -s http://localhost:8089/api/hardware | head -c 500; echo

boot-enable:
	@echo "== Автозапуск HomeLab =="
	@sudo systemctl enable --now docker
	@sudo mkdir -p /etc/systemd/system/docker.service.d
	@sudo cp scripts/docker-homelib-mounts.conf /etc/systemd/system/docker.service.d/homelib-mounts.conf
	@sudo cp scripts/homelib.service /etc/systemd/system/homelib.service
	@sudo systemctl daemon-reload
	@sudo systemctl enable --now homelib.service
	@echo ""
	@sudo systemctl status --no-pager homelib.service | head -20
	@echo ""
	@echo "Проверьте, что HDD монтируются через /etc/fstab (см. README)."

photos-up:
	@test -f .env.immich || (echo "Нет .env.immich. Сначала: cp .env.immich.example .env.immich && nano .env.immich"; exit 1)
	@$(PHOTOS_COMPOSE) up -d

photos-down:
	@$(PHOTOS_COMPOSE) down

photos-logs:
	@$(PHOTOS_COMPOSE) logs -f --tail=100

penpot-up:
	@test -f .env.penpot || (echo "Нет .env.penpot. Сначала: cp .env.penpot.example .env.penpot && nano .env.penpot"; exit 1)
	@mkdir -p /mnt/hdd2/docker/penpot/postgres /mnt/hdd2/docker/penpot/assets
	@if [ "$$(stat -c '%u' /mnt/hdd2/docker/penpot/assets 2>/dev/null)" != "1001" ]; then \
		echo "Внимание: /mnt/hdd2/docker/penpot/assets должен принадлежать UID 1001 (penpot), иначе импорт и загрузка файлов падают с AccessDenied."; \
		echo "Выполните: sudo chown -R 1001:1001 /mnt/hdd2/docker/penpot/assets"; \
	fi
	@$(PENPOT_COMPOSE) up -d --remove-orphans
	@docker exec homelib-nginx nginx -s reload 2>/dev/null || true
	@echo "Penpot запущен: http://IP:24/design/ (адрес — PENPOT_PUBLIC_URI в .env.penpot)"

penpot-down:
	@$(PENPOT_COMPOSE) down

penpot-logs:
	@$(PENPOT_COMPOSE) logs -f --tail=100

penpot-status:
	@$(PENPOT_COMPOSE) ps

aska-up:
	@test -f .env.aska || (echo "Нет .env.aska. Сначала: cp .env.aska.example .env.aska && nano .env.aska"; exit 1)
	@mkdir -p /mnt/hdd2/docker/aska/server /mnt/hdd2/docker/aska/saves /mnt/hdd2/docker/aska/bepinex/plugins /mnt/hdd2/docker/aska/bepinex/config 2>/dev/null || true
	@$(ASKA_COMPOSE) up -d
	@echo "ASKA: первый старт качает сервер из Steam, следите: make aska-logs"

aska-down:
	@$(ASKA_COMPOSE) down

aska-logs:
	@$(ASKA_COMPOSE) logs -f --tail=100

aska-status:
	@$(ASKA_COMPOSE) ps
	@docker exec aska-server tail -n 15 /home/steam/aska_server/logs/aska_game_output.log 2>/dev/null || true

game-mode:
	@echo "== Игровой режим: watcher =="
	@sudo install -d -m 700 /var/lib/homelab-game-mode
	@sudo install -m 755 scripts/game-mode.sh /opt/homelab/game-mode.sh
	@sudo install -m 755 scripts/game-mode-watch.sh /opt/homelab/game-mode-watch.sh
	@sudo install -m 644 scripts/homelab-game-mode.service /etc/systemd/system/homelab-game-mode.service
	@sudo systemctl daemon-reload
	@sudo systemctl enable --now homelab-game-mode
	@sudo systemctl status --no-pager homelab-game-mode | head -12

game-on:
	@sudo bash scripts/game-mode.sh on

game-off:
	@sudo bash scripts/game-mode.sh off

game-status:
	@sudo bash scripts/game-mode.sh status

calibre-autoadd:
	@echo "== Calibre autoadd: timer =="
	@sudo install -d -m 755 /opt/homelab
	@sudo install -m 755 scripts/calibre-autoadd.py /opt/homelab/calibre-autoadd.py
	@sudo install -m 644 scripts/calibre-autoadd.service /etc/systemd/system/calibre-autoadd.service
	@sudo install -m 644 scripts/calibre-autoadd.timer /etc/systemd/system/calibre-autoadd.timer
	@sudo systemctl daemon-reload
	@sudo systemctl enable --now calibre-autoadd.timer
	@sudo systemctl start calibre-autoadd.service
	@sudo systemctl status --no-pager calibre-autoadd.timer | head -12

clean:
	@echo "== Очистка Docker =="
	@docker image prune -f
	@docker system prune -f
	@rm -rf /tmp/nginx-* 2>/dev/null || true
	@echo "Готово."
