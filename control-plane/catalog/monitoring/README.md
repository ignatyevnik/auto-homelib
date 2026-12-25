# Prometheus + Grafana (application catalog)

Приложение `prometheus` в Control Plane поднимает небольшой observability-стек:

| Сервис | Порт | Назначение |
|---|---:|---|
| Prometheus | `9090` | Сбор метрик, PromQL, правила алертов |
| Grafana | `3000` | Дашборды и графики |
| node_exporter | `9100` | CPU, RAM, диски, сеть хоста |
| cAdvisor | `8080` | Метрики контейнеров |

## Установка

1. В `/apps/` откройте каталог и установите **Prometheus + Grafana**.
2. Нужны образы:

```text
prom/prometheus:v2.55.1
grafana/grafana:11.6.0
prom/node-exporter:v1.9.1
gcr.io/cadvisor/cadvisor:v0.49.1
```

3. Откройте:

```text
http://192.168.1.38:9090/          Prometheus
http://192.168.1.38:3000/          Grafana
http://192.168.1.38:9100/metrics   node_exporter
http://192.168.1.38:8080/          cAdvisor
```

## Grafana

Логин — `admin`. Пароль генерируется при установке и хранится в сгенерированном compose-файле:

```bash
sudo python3 -c "import json; d=json.load(open('/var/lib/homelab-control-plane/apps/prometheus/compose.json')); print(d['services']['grafana']['environment']['GF_SECURITY_ADMIN_PASSWORD'])"
```

Также его можно сбросить:

```bash
docker exec -it homelab-app-prometheus-grafana grafana cli admin reset-admin-password
```

Datasource `Prometheus` и дашборд **HomeLab Overview** подключаются автоматически из `provisioning/`.

## Алерты

В `prometheus/alerts.yml` описаны правила:

- `HomeLabTargetDown` — цель не отвечает 2 минуты;
- `HomeLabHighCPU` — CPU выше 90% 10 минут;
- `HomeLabHighMemory` — доступная RAM меньше 10% 10 минут;
- `HomeLabDiskLow` — свободно меньше 10% на файловой системе 10 минут.

Alertmanager в этот каталог не входит: правила видны в Prometheus UI (`/alerts`, `/rules`). Для уведомлений можно добавить Alertmanager и настроить ntfy/e-mail/webhook отдельно.

## Game mode

Во время игрового режима остаются:

- `node_exporter` (label `homelab.keep-running=true`);
- Glances;
- Dozzle.

Prometheus, Grafana и cAdvisor останавливаются watcher-ом и возвращаются после остановки игры. Поэтому в игре быстрый обзор нагрузки даёт Glances, а история метрик продолжит собираться после возвращения Prometheus.

## Ограничения

- Порты 9090/3000/9100/8080 не публиковать в интернет; это LAN-only.
- retention Prometheus — 15 дней; при необходимости измените `--storage.tsdb.retention.time` в `apps.json`.
- Метрики cAdvisor могут быть неполными без дополнительных capabilities; базовые метрики контейнеров доступны.
- Каталог и конфиги лежат в репозитории; данные — в `/mnt/hdd2/docker/apps/prometheus`.
