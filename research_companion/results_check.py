"""Reported numbers checked against supplied logs and result files.

A paper reports "92.3% accuracy". The researcher points this check at the
folder their experiments wrote, and it looks for each reported number in the
files there. No model is called and nothing leaves the machine.

It is arithmetic, not judgement, and it says so:

* **Not found** means the number is not in the files that were read. The run
  may simply not be in the folder. It is never reported as wrong.
* **Found** means a logged value rounds to the reported one. It does not show
  that the paper describes that run.
* When no file could be read, nothing was checked, and the result says that
  instead of listing every number as missing.

Only numbers that carry enough digits to mean something are looked for: a
decimal point or a percent sign, and at least three significant digits. A
whole number, or "0.5", is in almost any log by chance.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

#: File types read as text logs or result files.
TEXT_SUFFIXES = frozenset({
    ".log", ".txt", ".out", ".err", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".md", ".ipynb",
})
#: A file larger than this is skipped, and listed as skipped.
MAX_FILE_BYTES = 5_000_000
#: At most this many files are read; the rest are listed as skipped.
MAX_FILES = 2_000
#: Fewer significant digits than this match too much by chance.
MIN_SIGNIFICANT_DIGITS = 3

NOT_TEXT = "not a text log or result file"

LIMITS = [
    "Not found means the number is not in the files that were read. "
    "It does not mean the number is wrong.",
    "Found means a logged value rounds to the reported one. "
    "It does not show the paper describes that run.",
    "Only numbers with a decimal point or a percent sign, and at least "
    "three digits, are checked.",
]

# A number in the paper: digits, an optional decimal part, an optional percent
# sign. Not part of a longer token (a version "3.10.12", an identifier
# "2301.12345v2", a DOI "10.48550/...", an exponent "1.5e-4").
_REPORTED_RE = re.compile(
    r"(?<![\w.:/\-])(\d{1,3}(?:\.\d+)?)(\s?%)?(?![\w/]|\.\d|[eE][-+]?\d)")
# A number in a log: any decimal or integer, with an optional exponent.
_LOGGED_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w]|\.\d)")


@dataclass(frozen=True)
class Reported:
    """One number the paper reports."""
    text: str          # as written, e.g. "92.3%"
    value: Decimal
    decimals: int
    percent: bool
    context: str


@dataclass
class SuppliedFiles:
    """Every number in the files that were read, and which files were not."""
    #: (value, decimals, file, line, as written)
    numbers: list[tuple[Decimal, int, str, int, str]] = field(default_factory=list)
    files_read: list[str] = field(default_factory=list)
    files_skipped: list[tuple[str, str]] = field(default_factory=list)


def _significant_digits(number: str) -> int:
    return len(number.replace(".", "").lstrip("0"))


def _body_without_references(text: str) -> str:
    from research_companion.refcheck.parse import bibliography_section

    bib = bibliography_section(text)
    if bib and bib in text:
        return text[:text.rindex(bib)]
    return text


def reported_numbers(text: str) -> list[Reported]:
    """The numbers in a paper's text that this check looks for, in order of
    first appearance, each once. The reference list is not scanned."""
    body = _body_without_references(text or "")
    seen: set[tuple[Decimal, bool]] = set()
    out: list[Reported] = []
    for m in _REPORTED_RE.finditer(body):
        number, percent = m.group(1), bool(m.group(2))
        if "." not in number and not percent:
            continue
        if _significant_digits(number) < MIN_SIGNIFICANT_DIGITS:
            continue
        value = Decimal(number)
        if (value, percent) in seen:
            continue
        seen.add((value, percent))
        context = re.sub(r"\s+", " ", body[max(0, m.start() - 60):m.end() + 60]).strip()
        decimals = len(number.split(".")[1]) if "." in number else 0
        out.append(Reported(text=number + ("%" if percent else ""), value=value,
                            decimals=decimals, percent=percent, context=context))
    return out


def read_supplied_files(folder: str | Path, *, max_bytes: int = MAX_FILE_BYTES,
                        max_files: int = MAX_FILES) -> SuppliedFiles:
    """Read every text log and result file under *folder*.

    Raises FileNotFoundError when the folder does not exist: a wrong path must
    not look like a folder with nothing in it.
    """
    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError(f"not a folder: {root}")
    index = SuppliedFiles()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        name = path.relative_to(root).as_posix()
        if path.suffix.lower() not in TEXT_SUFFIXES and path.suffix:
            index.files_skipped.append((name, NOT_TEXT))
            continue
        if len(index.files_read) >= max_files:
            index.files_skipped.append((name, f"more than {max_files:,} files"))
            continue
        try:
            if path.stat().st_size > max_bytes:
                index.files_skipped.append((name, f"larger than {max_bytes:,} bytes"))
                continue
            raw = path.read_bytes()
        except OSError as exc:
            index.files_skipped.append((name, f"could not be read ({type(exc).__name__})"))
            continue
        if b"\x00" in raw:
            index.files_skipped.append((name, NOT_TEXT))
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            index.files_skipped.append((name, NOT_TEXT))
            continue
        index.files_read.append(name)
        index_text(index, name, text)
    return index


def index_text(index: SuppliedFiles, name: str, text: str) -> None:
    """Add every number in *text* to *index*, recorded as coming from *name*.

    Public so a caller holding text that is not a file on disk (a table that
    was already read, a cited passage) can look numbers up the same way.
    """
    for line_no, line in enumerate(text.splitlines(), start=1):
        for m in _LOGGED_RE.finditer(line):
            token = m.group(0)
            try:
                value = Decimal(token)
            except InvalidOperation:
                continue
            if not value.is_finite():
                continue
            decimals = max(0, -value.as_tuple().exponent)
            index.numbers.append((value, decimals, name, line_no, token))


def find_number(reported: Reported, index: SuppliedFiles) -> dict | None:
    """Where *reported* appears in *index*, or None. Same rule as check_results."""
    return _find(reported, index)


def _rounds_to(logged: Decimal, logged_decimals: int, target: Decimal, decimals: int) -> bool:
    """Whether *logged* is the same quantity as *target* written to more (or
    as many) decimal places. A log value with fewer decimals than the paper
    reports cannot confirm it."""
    if logged_decimals < decimals:
        return False
    quantum = Decimal(1).scaleb(-decimals)
    return any(logged.quantize(quantum, rounding=mode) == target
               for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN))


def _find(reported: Reported, index: SuppliedFiles) -> dict | None:
    for value, decimals, name, line_no, token in index.numbers:
        hit = _rounds_to(value, decimals, reported.value, reported.decimals)
        if not hit and reported.percent:
            # 92.3% may be logged as the fraction 0.923...
            hit = _rounds_to(value * 100, decimals - 2, reported.value, reported.decimals)
        if hit:
            return {"file": name, "line": line_no, "value": token}
    return None


def _files(n: int) -> str:
    return f"{n} file" if n == 1 else f"{n} files"


def check_results(paper_text: str, folder: str | Path, *,
                  max_bytes: int = MAX_FILE_BYTES, max_files: int = MAX_FILES) -> dict:
    """Look for each number the paper reports in the files under *folder*.

    Returns ``checked`` (False when no file could be read), ``items`` (one per
    reported number: text, context, status ``found`` / ``not_found``, and
    where it was found), ``counts``, ``files_read``, ``files_skipped`` with
    the reason for each, a one-line ``summary`` and the ``limits`` of what the
    result shows.
    """
    reported = reported_numbers(paper_text)
    index = read_supplied_files(folder, max_bytes=max_bytes, max_files=max_files)
    skipped = [{"file": name, "reason": reason} for name, reason in index.files_skipped]
    base = {"files_read": list(index.files_read), "files_skipped": skipped, "limits": list(LIMITS)}

    if not index.files_read:
        return {**base, "checked": False, "items": [],
                "counts": {"reported": len(reported), "found": 0, "not_found": 0},
                "summary": ("Not checked: none of the supplied files could be read as a "
                            f"text log or result file. Skipped {len(skipped)}.")}

    items = []
    for r in reported:
        where = _find(r, index)
        items.append({"number": r.text, "context": r.context,
                      "status": "found" if where else "not_found", "where": where})
    found = sum(1 for i in items if i["status"] == "found")
    missing = len(items) - found
    read_line = f"Read {_files(len(index.files_read))}, skipped {len(skipped)}."
    if not items:
        summary = f"The paper reports no number this check looks for. {read_line}"
    else:
        noun = "reported number appears" if len(items) == 1 else "reported numbers appear"
        tail = ("none is missing" if not missing
                else "1 does not" if missing == 1 else f"{missing} do not")
        summary = f"{found} of {len(items)} {noun} in the supplied files; {tail}. {read_line}"
    return {**base, "checked": True, "items": items,
            "counts": {"reported": len(items), "found": found, "not_found": missing},
            "summary": summary}
