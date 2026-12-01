"""Fetch one split of the public HALLMARK dataset at a pinned commit.

The file is trusted only if its sha256 matches the value pinned here. A file
that differs is refused and nothing is written, so an error page or a changed
upstream can never be mistaken for the dataset. Only the development split is
offered; the held-out test split is deliberately not fetchable.

    python -m research_companion.eval.hallmark_fetch [--split dev_public] [--dest eval/cases/hallmark]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
import uuid
from collections.abc import Callable
from pathlib import Path

from research_companion.store import atomic_write_text

REPO = "rpatrik96/hallmark"
COMMIT = "848b453eb37c5cabeaa5ed73c2865e0f95af52c6"
SPLITS: dict[str, dict] = {
    "dev_public": {
        "path": "data/v1.2/dev_public.jsonl",
        "sha256": "7e7576ea26337a4075df9d4a3acad7c9a252583e659e235c355233a221286f7f",
        "bytes": 1031745,
    },
}

_TIMEOUT_SECONDS = 60
_USER_AGENT = "research-companion-eval"


class ChecksumMismatch(ValueError):
    """The downloaded bytes are not the pinned file."""


def source_path(file: Path) -> Path:
    """The provenance record that sits beside *file*."""
    return file.with_name(file.name + ".source.json")


def _default_download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:  # noqa: S310
        return response.read()


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def fetch_split(
    split: str,
    dest_dir: Path,
    *,
    download: Callable[[str], bytes] | None = None,
) -> dict:
    """Download *split* into *dest_dir*, verify it, and write its source record."""
    if split not in SPLITS:
        raise ValueError(f"unknown split {split!r}; available: {', '.join(SPLITS)}")
    pinned = SPLITS[split]
    url = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/{pinned['path']}"
    data = (download or _default_download)(url)
    got = hashlib.sha256(data).hexdigest()
    if got != pinned["sha256"]:
        raise ChecksumMismatch(
            f"{split}: expected sha256 {pinned['sha256']}, got {got} ({len(data)} bytes); nothing was written"
        )
    record = {
        "repository": REPO,
        "commit": COMMIT,
        "path": pinned["path"],
        "split": split,
        "sha256": got,
        "bytes": len(data),
        "url": url,
    }
    target = Path(dest_dir) / f"{split}.jsonl"
    _write_bytes_atomic(target, data)
    atomic_write_text(source_path(target), json.dumps(record, indent=2) + "\n")
    return record


def main(argv: list[str] | None = None, *, download: Callable[[str], bytes] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hallmark_fetch", description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=list(SPLITS), default="dev_public")
    parser.add_argument("--dest", default="eval/cases/hallmark")
    args = parser.parse_args(argv)
    try:
        record = fetch_split(args.split, Path(args.dest), download=download)
    except (ChecksumMismatch, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    target = Path(args.dest) / f"{args.split}.jsonl"
    print(f"fetched {target} ({record['bytes']} bytes, sha256 {record['sha256']}) from {REPO}@{record['commit']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
