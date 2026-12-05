# Prefetch образов

Скрипт скачивает образы приложений из каталога в OCI-раскладку на HDD2.
Он **не** загружает их в Docker и **не** создаёт контейнеры.

## Требования

- Linux-сервер с `python3`;
- `skopeo`:
  ```bash
  sudo apt update
  sudo apt install -y skopeo
  ```
- свободное место на HDD2;
- доступ в интернет к Docker Hub и GHCR.

## Запуск

Из корня репозитория:

```bash
cd ~/auto-homelib
sudo bash control-plane/scripts/prefetch-images.sh
```

Проверка без скачивания:

```bash
bash control-plane/scripts/prefetch-images.sh --dry-run
```

Только одно приложение:

```bash
sudo bash control-plane/scripts/prefetch-images.sh --app paperless-ngx
```

Другой каталог:

```bash
sudo ROOT=/mnt/hdd2/docker/offline-images \
  bash control-plane/scripts/prefetch-images.sh
```

## Что появится

```text
/mnt/hdd2/docker/offline-images/
├── dozzle/
│   └── main/
│       ├── .complete
│       ├── .meta
│       ├── blobs/
│       ├── index.json
│       └── oci-layout
├── paperless-ngx/
│   ├── main/
│   ├── database/
│   ├── redis/
│   ├── gotenberg/
│   └── tika/
└── images.lock
```

`images.lock` содержит:

```text
app=...
role=...
ref=...
digest=sha256:...
arch=amd64
copied_at=...
```

## Повторный запуск

Уже завершённые образы пропускаются, если совпадает `ref`. Это позволяет
дозагрузить прерванную сессию.

## Проверка

```bash
sudo bash control-plane/scripts/verify-images.sh
```

## Загрузка в Docker после апгрейда

```bash
sudo bash control-plane/scripts/load-images.sh
```

Только одно приложение:

```bash
sudo bash control-plane/scripts/load-images.sh --app dozzle
```

`load-images.sh` использует `skopeo copy oci:... docker-daemon:...`. После
загрузки можно устанавливать приложение через будущую панель.

## Перенос на офлайн-машину

OCI-раскладка переносима. Можно скачать её на другой машине с `skopeo` и
скопировать каталог:

```bash
rsync -a /mnt/hdd2/docker/offline-images/ user@server:/mnt/hdd2/docker/offline-images/
```

На сервере `load-images.sh` загрузит образы в Docker без интернета.

## Ограничения

- скачиваются только образы, не данные и не volumes;
- Paperless-ngx требует несколько образов: main, Postgres, Redis, Gotenberg, Tika;
- теги в каталоге могут устареть — панель позже будет проверять digest и
  предлагать обновление;
- для приватных образов нужен `skopeo login`.

## Оценка объёма

Ориентировочно 4–7 ГБ для всех 14 образов без учёта нескольких тегов.
На HDD2 сейчас достаточно свободного места.
