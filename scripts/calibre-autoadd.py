#!/usr/bin/env python3
"""Import newly dropped books from CALIBRE_AUTOADD_DIR into the Calibre library.

Designed for a root-owned systemd timer. Calibre itself is run as the library
owner (UID 1000); the container is stopped only when there is something to do.
Processed files are moved to <inbox>/.imported/<timestamp>/ so the next timer
tick cannot import them again. Sidecar files (.rgb/.tps/.alm) are ignored.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

LIBRARY = Path(os.environ.get("CALIBRE_LIBRARY", "/mnt/hdd1/docker/books"))
INBOX = Path(os.environ.get("CALIBRE_AUTOADD_DIR", "/mnt/hdd1/downloads/autoaddbooks"))
PROCESSED = INBOX / ".imported"
CONTAINER = os.environ.get("CALIBRE_CONTAINER", "homelib-calibre")
CALIBREDB = os.environ.get("CALIBREDB", "/usr/bin/calibredb")
LIBRARY_USER = os.environ.get("CALIBRE_LIBRARY_USER", "malkavlib")
LIBRARY_HOME = os.environ.get("CALIBRE_LIBRARY_HOME", "/home/malkavlib")
SUPPORTED = {
    "fb2", "rtf", "pdf", "doc", "docx", "txt", "epub", "mobi", "azw",
    "azw3", "djvu", "djv", "lit", "prc", "pdb", "cbz", "cbr", "odt", "html", "md",
}


def log(message: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}", flush=True)


def candidates() -> list[Path]:
    result: list[Path] = []
    if not INBOX.is_dir():
        return result
    for root, dirs, files in os.walk(INBOX):
        dirs[:] = sorted(d for d in dirs if d != ".imported" and not d.startswith("."))
        for name in sorted(files):
            path = Path(root) / name
            if path.is_file() and path.suffix.lower().lstrip(".") in SUPPORTED:
                result.append(path)
    return result


def run(command: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def stop_container() -> None:
    result = run(["docker", "stop", CONTAINER], timeout=60)
    if result.returncode != 0:
        log(f"WARN docker stop {CONTAINER}: {result.stderr.strip()[-300:]}")


def start_container() -> None:
    result = run(["docker", "start", CONTAINER], timeout=60)
    if result.returncode != 0:
        log(f"WARN docker start {CONTAINER}: {result.stderr.strip()[-300:]}")


def backup_database() -> None:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = LIBRARY / f"metadata.db.bak-autoadd-{stamp}"
    shutil.copy2(LIBRARY / "metadata.db", backup)
    backups = sorted(LIBRARY.glob("metadata.db.bak-autoadd-*"))
    for old in backups[:-5]:
        try:
            old.unlink()
        except OSError as exc:
            log(f"WARN cannot prune backup {old.name}: {exc}")
    log(f"backup: {backup.name}")


def move_processed(path: Path, batch: str) -> None:
    relative = path.relative_to(INBOX)
    destination = PROCESSED / batch / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(destination))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="only list candidate files")
    args = parser.parse_args()

    if not (LIBRARY / "metadata.db").is_file():
        log(f"library not found: {LIBRARY}/metadata.db")
        return 2
    files = candidates()
    if not files:
        return 0
    log(f"found {len(files)} candidate book file(s)")
    if args.dry_run:
        for path in files:
            log(f"WOULD IMPORT {path.relative_to(INBOX)}")
        return 0

    stop_container()
    added = failed = 0
    batch = time.strftime("%Y%m%d-%H%M%S")
    try:
        backup_database()
        for path in files:
            command = [
                "runuser", "-u", LIBRARY_USER, "--",
                "env", f"HOME={LIBRARY_HOME}",
                CALIBREDB, "add", "--with-library", str(LIBRARY),
                "--automerge=ignore", str(path),
            ]
            try:
                result = run(command, timeout=180)
            except subprocess.TimeoutExpired:
                failed += 1
                log(f"FAIL timeout: {path.relative_to(INBOX)}")
                continue
            if result.returncode == 0:
                move_processed(path, batch)
                added += 1
                log(f"IMPORTED {path.relative_to(INBOX)}")
            else:
                failed += 1
                log(f"FAIL {path.relative_to(INBOX)}: {result.stderr.strip()[-500:]}")
    finally:
        start_container()
    log(f"done: imported={added} failed={failed} batch={batch}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
