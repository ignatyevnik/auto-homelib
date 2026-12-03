# ============================================================================
# HomeLab — управление стеком
# Использование: make help
# ============================================================================

-include .env

COMPOSE      ?= docker compose
SERVER_IP    ?= 192.168.1.46
WEB_PORT     ?= 24
SERVICE      ?=

.PHONY: help install start stop restart logs status fix-perms test-network \
        maps-doctor maps-status clean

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

clean:
	@echo "== Очистка Docker =="
	@docker image prune -f
	@docker system prune -f
	@rm -rf /tmp/nginx-* 2>/dev/null || true
	@echo "Готово."
