# Calibre: автоимпорт книг

Calibre-Web не следит за папками сам. Для папки автоимпорта используется отдельный
systemd-timer, который запускает `scripts/calibre-autoadd.py`.

## Как работает

- папка входящих: `/mnt/hdd1/downloads/autoaddbooks/`;
- таймер проверяет её каждые 5 минут (и через 2 минуты после загрузки);
- поддерживаются книги `fb2`, `rtf`, `pdf`, `doc`, `docx`, `txt`, `epub`, `mobi`,
  `azw`, `azw3`, `djvu`, `djv`, `lit`, `prc`, `pdb`, `cbz`, `cbr`, `odt`, `html`, `md`;
- `.rgb`, `.tps`, `.alm` и другие sidecar-файлы игнорируются;
- если новых книг нет, Calibre-Web не перезапускается;
- при импорте контейнер `homelib-calibre` кратковременно останавливается,
  делается копия `metadata.db`, книги добавляются через `calibredb add
  --automerge=ignore`, после чего контейнер запускается снова;
- успешно обработанные исходники переносятся в
  `autoaddbooks/.imported/<дата>/`, чтобы не импортироваться повторно;
- при ошибке файл остаётся во входящей папке, ошибка пишется в journal.

## Установка

```bash
cd ~/auto-homelib
sudo make calibre-autoadd
```

Проверка:

```bash
sudo systemctl status calibre-autoadd.timer --no-pager
sudo systemctl list-timers '*calibre*'
sudo journalctl -u calibre-autoadd.service -n 80 --no-pager
sudo python3 /opt/homelab/calibre-autoadd.py --dry-run
```

## Использование

Просто положи книгу или папку с книгами в:

```text
/mnt/hdd1/downloads/autoaddbooks/
```

Через несколько минут она появится в Calibre-Web. После обработки исходник
перемещается в скрытую папку `.imported` внутри `autoaddbooks`.

Остановить / отключить:

```bash
sudo systemctl disable --now calibre-autoadd.timer
```

Запустить вручную:

```bash
sudo systemctl start calibre-autoadd.service
```

## Резервные копии

Перед каждым импортом создаётся `metadata.db.bak-autoadd-<дата>` в библиотеке;
скрипт хранит последние 5 таких копий. Основные файлы книг остаются в библиотеке,
оригиналы после импорта — в `.imported/`.
