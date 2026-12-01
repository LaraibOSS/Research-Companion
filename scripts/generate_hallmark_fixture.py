"""Regenerate tests/fixtures/hallmark_dev_sample.jsonl from the real HALLMARK file.

The fixture is 15 rows copied unchanged, in file order, from the ``dev_public``
split of HALLMARK: the first row of each hallucination type (14) and the first
VALID row. It is generated, never typed by hand, so the adapter tests run on
what the dataset really contains.

Source: dataset HALLMARK, repository rpatrik96/hallmark (MIT licence), pinned
at commit 848b453eb37c5cabeaa5ed73c2865e0f95af52c6
(path data/v1.2/dev_public.jsonl).

    python -m research_companion.eval.hallmark_fetch
    python scripts/generate_hallmark_fixture.py eval/cases/hallmark/dev_public.jsonl

A source whose sha256 does not match the pinned split is refused: nothing is
written and the exit status is non-zero.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research_companion.eval.hallmark_fetch import SPLITS  # noqa: E402

OUT = ROOT / "tests" / "fixtures" / "hallmark_dev_sample.jsonl"


def select_rows(lines: list[str]) -> list[str]:
    """The first row of each hallucination type, and the first VALID row."""
    seen: set[str] = set()
    chosen: list[str] = []
    for line in lines:
        if not line.strip():
            continue
        obj = json.loads(line)
        is_valid = str(obj.get("label", "")).upper() == "VALID"
        key = "VALID" if is_valid else str(obj.get("hallucination_type"))
        if key not in seen:
            seen.add(key)
            chosen.append(line)
    return chosen


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python scripts/generate_hallmark_fixture.py SRC", file=sys.stderr)
        return 2
    data = pathlib.Path(args[0]).read_bytes()
    want = SPLITS["dev_public"]["sha256"]
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        print(f"refusing {args[0]}: sha256 {got} does not match the pinned {want}",
              file=sys.stderr)
        return 1
    rows = select_rows(data.decode("utf-8").split("\n"))
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("".join(row + "\n" for row in rows))
    print(f"wrote {OUT.relative_to(ROOT)} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
