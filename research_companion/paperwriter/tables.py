"""Tables read from the researcher's own result files. No model, no network.

Every cell is kept as it is written in the file. A paper's numbers must be
the experiment's numbers, so nothing is rounded, reformatted or computed here.
"""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

from research_companion.paperwriter.project import next_id

MAX_FILES = 200
MAX_FILE_BYTES = 2_000_000
MAX_ROWS = 60
MAX_COLS = 12
_MD_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")
_MD_RULE_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _caption(path: Path) -> str:
    return re.sub(r"[_\-]+", " ", path.stem).strip().capitalize() or path.name


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def _shape(columns: list[str], rows: list[list[str]]) -> dict | None:
    """Trim to the limits and say what was dropped. None when it is not a table."""
    if len(columns) < 2 or not rows:
        return None
    dropped_cols = max(0, len(columns) - MAX_COLS)
    columns = columns[:MAX_COLS]
    rows = [(r + [""] * len(columns))[:len(columns)] for r in rows]
    total = len(rows)
    return {"columns": columns, "rows": rows[:MAX_ROWS], "n_rows_total": total,
            "rows_dropped": max(0, total - MAX_ROWS), "columns_dropped": dropped_cols}


def _from_records(records: list) -> dict | None:
    rows_in = [r for r in records if isinstance(r, dict)]
    if not rows_in or len(rows_in) != len(records):
        return None
    columns: list[str] = []
    for r in rows_in:
        for key in r:
            if str(key) not in columns:
                columns.append(str(key))
    return _shape(columns, [[_cell(r.get(c)) for c in columns] for r in rows_in])


def _from_json(text: str) -> list[dict]:
    # Numbers are kept as their text, so 0.50 stays 0.50.
    data = json.loads(text, parse_float=str, parse_int=str)
    if isinstance(data, list):
        table = _from_records(data)
        return [table] if table else []
    if isinstance(data, dict) and data:
        values = list(data.values())
        if all(isinstance(v, dict) for v in values):
            records = [{"name": k, **v} for k, v in data.items()]
            table = _from_records(records)
            return [table] if table else []
        if all(not isinstance(v, (dict, list)) for v in values):
            table = _shape(["metric", "value"], [[str(k), _cell(v)] for k, v in data.items()])
            return [table] if table else []
        out = []
        for key, value in data.items():
            if isinstance(value, list):
                table = _from_records(value)
                if table:
                    out.append({**table, "name": str(key)})
        return out
    return []


def _from_jsonl(text: str) -> list[dict]:
    records = []
    for line in text.splitlines():
        if line.strip():
            records.append(json.loads(line, parse_float=str, parse_int=str))
    table = _from_records(records)
    return [table] if table else []


def _from_delimited(text: str, delimiter: str) -> list[dict]:
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in r)]
    if len(rows) < 2:
        return []
    table = _shape([c.strip() for c in rows[0]], [[c.strip() for c in r] for r in rows[1:]])
    return [table] if table else []


def _from_markdown(text: str) -> list[dict]:
    out, block = [], []

    def flush() -> None:
        if len(block) >= 2 and _MD_RULE_RE.match(block[1]):
            cells = [[c.strip() for c in _MD_ROW_RE.match(line).group(1).split("|")]
                     for line in (block[0], *block[2:]) if _MD_ROW_RE.match(line)]
            if len(cells) >= 2:
                table = _shape(cells[0], cells[1:])
                if table:
                    out.append(table)
        block.clear()

    for line in text.splitlines():
        if _MD_ROW_RE.match(line) or (block and _MD_RULE_RE.match(line)):
            block.append(line)
        else:
            flush()
    flush()
    return out


_READERS = {
    ".csv": lambda t: _from_delimited(t, ","),
    ".tsv": lambda t: _from_delimited(t, "\t"),
    ".json": _from_json,
    ".jsonl": _from_jsonl,
    ".md": _from_markdown,
}


def find_tables(folder: str | Path) -> dict:
    """Every table in the result files under *folder*.

    Returns ``tables``, ``files_read`` and ``files_skipped`` (name and reason).
    Raises FileNotFoundError when the folder does not exist: a wrong path must
    not look like a folder with no tables in it.
    """
    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError(f"not a folder: {root}")
    tables: list[dict] = []
    read: list[str] = []
    skipped: list[list[str]] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        name = path.relative_to(root).as_posix()
        reader = _READERS.get(path.suffix.lower())
        if reader is None:
            skipped.append([name, "not a kind of file tables are read from (.csv, .tsv, .json, .jsonl, .md)"])
            continue
        if len(read) >= MAX_FILES:
            skipped.append([name, f"more than {MAX_FILES} files"])
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                skipped.append([name, f"larger than {MAX_FILE_BYTES:,} bytes"])
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            skipped.append([name, f"could not be read ({type(exc).__name__})"])
            continue
        try:
            found = reader(text)
        except (ValueError, csv.Error) as exc:
            skipped.append([name, f"could not be parsed ({type(exc).__name__})"])
            continue
        read.append(name)
        if not found:
            skipped.append([name, "no table found in it"])
            continue
        for i, table in enumerate(found, start=1):
            caption = _caption(path)
            if table.get("name"):
                caption = f"{caption}: {table.pop('name')}"
            elif len(found) > 1:
                caption = f"{caption} ({i})"
            tables.append({"id": next_id(tables, "tab"), "caption": caption, "source": name,
                           "include": True, "section": "", **table})
    return {"tables": tables, "files_read": read, "files_skipped": skipped}


def merge_found(existing: list[dict], found: list[dict]) -> list[dict]:
    """*found*, keeping the caption, tick and placement the researcher already set.

    A table is the same table when it comes from the same file with the same
    columns. One whose file is gone is dropped: its numbers can no longer be shown.
    """
    def key(t: dict) -> tuple:
        return (t.get("source"), tuple(t.get("columns") or []))

    kept = {key(t): t for t in existing}
    out: list[dict] = []
    for table in found:
        old = kept.get(key(table))
        merged = dict(table)
        if old:
            merged.update({k: old[k] for k in ("caption", "include", "section") if k in old})
            merged["id"] = old["id"]
        else:
            merged["id"] = next_id(out + existing, "tab")
        out.append(merged)
    return out


def table_markdown(table: dict) -> str:
    def cell(text: str) -> str:
        return str(text).replace("|", "\\|").replace("\n", " ")

    cols = table.get("columns") or []
    lines = ["| " + " | ".join(cell(c) for c in cols) + " |",
             "| " + " | ".join("---" for _ in cols) + " |"]
    lines += ["| " + " | ".join(cell(c) for c in row) + " |" for row in table.get("rows") or []]
    return "\n".join(lines)


def tables_text(tables: list[dict]) -> str:
    """The tables as plain text, for looking a number up in them."""
    return "\n".join(" ".join([*t.get("columns", []), *sum(t.get("rows", []), [])]) for t in tables)
