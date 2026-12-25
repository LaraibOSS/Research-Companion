"""One saved paper project: the idea, the evidence, the outline and the text."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from research_companion import store

PROJECTS_DIR = "paper_projects"
VERSION = 1
_ID_RE = re.compile(r"^pp-[0-9a-f]{10}$")

#: Fields a caller may set directly. Everything else is written by a step.
EDITABLE = ("title", "idea", "venue", "results_folder", "authors", "latex_style")
#: ``parse_source`` of the library record a paper project is handed to the
#: Draft page as. It marks text this tool wrote, not a paper that was read.
HANDOFF_SOURCE = "paper-writer"
#: A LaTeX style is named, never a path: the name goes into \usepackage.
LATEX_STYLE_RE = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")


class ProjectError(ValueError):
    """A paper project could not be read or written, with a plain reason."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dir() -> Path:
    base = store.workspace_path(PROJECTS_DIR)
    if base is None:
        raise ProjectError("No research is open, so there is nowhere to save a paper project.")
    return base


def _path(project_id: str) -> Path:
    # The id becomes a file name, so only the shape this module mints is accepted.
    if not _ID_RE.match(project_id or ""):
        raise ProjectError(f"Not a paper project id: {project_id!r}")
    return _dir() / f"{project_id}.json"


def new_project(title: str, idea: str = "", *, venue: str = "", results_folder: str = "") -> dict:
    title = (title or "").strip()
    if not title:
        raise ProjectError("A paper project needs a title.")
    created = _now()
    digest = hashlib.sha1(f"{title}\n{created}".encode()).hexdigest()[:10]
    project = {
        "version": VERSION,
        "id": f"pp-{digest}",
        "title": title,
        "idea": (idea or "").strip(),
        "venue": (venue or "").strip(),
        "results_folder": (results_folder or "").strip(),
        "authors": "",
        "latex_style": "",
        "created_at": created,
        "updated_at": created,
        "outline": [],
        "tables": [],
        "tables_skipped": [],
        "figures": [],
        "sections": {},
    }
    save_project(project)
    return project


def save_project(project: dict) -> None:
    project["updated_at"] = _now()
    path = _path(project["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    store.atomic_write_text(path, json.dumps(project, indent=2, ensure_ascii=False))


def load_project(project_id: str) -> dict | None:
    """The project, or None when there is none with that id.

    A file that cannot be read raises: an unreadable project must not look
    like a project that was never made.
    """
    path = _path(project_id)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProjectError(f"The paper project {project_id} could not be read: {exc}") from exc
    if not isinstance(data, dict) or data.get("id") != project_id:
        raise ProjectError(f"The paper project {project_id} is not in the expected form.")
    return data


def list_projects() -> list[dict]:
    """Every project of the open research, newest first, without its text."""
    base = store.workspace_path(PROJECTS_DIR)
    if base is None or not base.is_dir():
        return []
    out = []
    for path in base.glob("pp-*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            out.append({"id": path.stem, "title": path.stem, "unreadable": True})
            continue
        sections = data.get("sections") or {}
        out.append({
            "id": data.get("id", path.stem),
            "title": data.get("title", ""),
            "updated_at": data.get("updated_at", ""),
            "n_sections": len(data.get("outline") or []),
            "n_written": sum(1 for s in sections.values() if (s or {}).get("text")),
            # Written by the benchmark, not by the owner: the page says so.
            "benchmark": bool(data.get("benchmark")),
        })
    return sorted(out, key=lambda p: p.get("updated_at", ""), reverse=True)


def next_id(items: list[dict], prefix: str) -> str:
    """An id not used by *items*: ``sec-3`` after ``sec-1`` and ``sec-2``."""
    used = set()
    for item in items:
        m = re.match(rf"^{re.escape(prefix)}-(\d+)$", str(item.get("id", "")))
        if m:
            used.add(int(m.group(1)))
    n = 1
    while n in used:
        n += 1
    return f"{prefix}-{n}"
