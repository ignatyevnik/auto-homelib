#!/usr/bin/env python3
"""Print header and metadata from a PMTiles v3 archive.

Usage:
    python3 scripts/pmtiles-info.py /mnt/hdd2/docker/pmtiles/russia.pmtiles

Standard library only. Handles gzip/none internal metadata compression;
brotli/zstd are supported only if the optional Python modules are installed.
"""

from __future__ import annotations

import gzip
import json
import struct
import sys
from pathlib import Path

TILE_TYPES = {
    0: "unknown",
    1: "mvt",
    2: "png",
    3: "jpeg",
    4: "webp",
    5: "avif",
    6: "maplibre-vector",
}
COMPRESSION = {0: "unknown", 1: "none", 2: "gzip", 3: "brotli", 4: "zstd"}


def decompress(data: bytes, compression: int) -> bytes:
    if compression == 1:
        return data
    if compression == 2:
        return gzip.decompress(data)
    if compression == 3:
        try:
            import brotli  # type: ignore

            return brotli.decompress(data)
        except ImportError as exc:
            raise RuntimeError("brotli module is not installed") from exc
    if compression == 4:
        try:
            import zstandard  # type: ignore

            return zstandard.ZstdDecompressor().decompress(data)
        except ImportError as exc:
            raise RuntimeError("zstandard module is not installed") from exc
    raise RuntimeError(f"unsupported internal compression: {compression}")


def read_info(path: Path) -> dict:
    with path.open("rb") as handle:
        header = handle.read(127)
        if len(header) < 127:
            raise ValueError("file is shorter than the 127-byte PMTiles header")

        magic = header[0:7]
        version = header[7]
        if magic != b"PMTiles":
            raise ValueError(
                f"not a PMTiles archive (magic={magic!r}); "
                "perhaps this is an MBTiles/SQLite file with a wrong extension"
            )
        if version != 3:
            raise ValueError(f"unsupported PMTiles version: {version}")

        root_off, root_len, meta_off, meta_len = struct.unpack_from("<QQQQ", header, 8)
        leaf_off, leaf_len, tile_off, tile_len = struct.unpack_from("<QQQQ", header, 40)
        addressed, entries, contents = struct.unpack_from("<QQQ", header, 72)
        clustered, internal_comp, tile_comp, tile_type, min_zoom, max_zoom = struct.unpack_from(
            "<BBBBBB", header, 96
        )

        metadata = {}
        if meta_len:
            handle.seek(meta_off)
            raw = handle.read(meta_len)
            try:
                metadata = json.loads(decompress(raw, internal_comp).decode("utf-8"))
            except Exception as exc:  # noqa: BLE001 - report metadata problems clearly
                metadata = {"_error": f"metadata decode failed: {exc}"}

    layers = []
    for layer in metadata.get("vector_layers", []) or []:
        if isinstance(layer, dict):
            layers.append(layer.get("id", "?"))

    return {
        "file": str(path),
        "size_bytes": path.stat().st_size,
        "version": version,
        "tile_type": TILE_TYPES.get(tile_type, f"unknown({tile_type})"),
        "tile_compression": COMPRESSION.get(tile_comp, f"unknown({tile_comp})"),
        "internal_compression": COMPRESSION.get(internal_comp, f"unknown({internal_comp})"),
        "clustered": bool(clustered),
        "min_zoom": min_zoom,
        "max_zoom": max_zoom,
        "addressed_tiles": addressed,
        "tile_entries": entries,
        "tile_contents": contents,
        "name": metadata.get("name"),
        "description": metadata.get("description"),
        "attribution": metadata.get("attribution"),
        "vector_layers": layers,
        "metadata_error": metadata.get("_error"),
    }


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} FILE.pmtiles", file=sys.stderr)
        return 2

    path = Path(sys.argv[1])
    if not path.is_file():
        print(f"file not found: {path}", file=sys.stderr)
        return 2

    try:
        info = read_info(path)
    except Exception as exc:  # noqa: BLE001 - CLI should print a useful message
        print(f"ERROR: {path}: {exc}", file=sys.stderr)
        return 1

    print(f"file:                 {info['file']}")
    print(f"size:                 {info['size_bytes'] / (1024**3):.2f} GiB")
    print(f"tile type:            {info['tile_type']}")
    print(f"tile compression:     {info['tile_compression']}")
    print(f"clustered:            {info['clustered']}")
    print(f"zoom:                 {info['min_zoom']}..{info['max_zoom']}")
    print(f"tiles:                {info['addressed_tiles']}")
    print(f"name:                 {info['name'] or '—'}")
    print(f"description:          {info['description'] or '—'}")
    print(f"attribution:          {info['attribution'] or '—'}")

    if info["metadata_error"]:
        print(f"metadata error:       {info['metadata_error']}")
    layers = info["vector_layers"]
    print(f"vector layers ({len(layers)}): {', '.join(layers) if layers else '—'}")

    if info["tile_type"] in {"png", "jpeg", "webp", "avif"}:
        print("style:                raster style required")
    elif layers and {"earth", "roads", "places"} & set(layers):
        print("style:                looks like Protomaps basemap schema")
    elif layers and {"transportation", "water", "building", "place"} & set(layers):
        print("style:                looks like OpenMapTiles/tilemaker schema")
    else:
        print("style:                schema not recognised; inspect vector_layers")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
