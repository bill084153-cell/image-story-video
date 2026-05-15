from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def project_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return (Path.cwd() / path).resolve()


def artifact_path(project: Path, value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path

    cwd_candidate = (Path.cwd() / path).resolve()
    if cwd_candidate.exists():
        return cwd_candidate

    project_candidate = (project / path).resolve()
    if project_candidate.exists():
        return project_candidate

    if path.parts and path.parts[0] in {"outputs", "output"}:
        return cwd_candidate
    return project_candidate


def relpath(project: Path, path: str | Path) -> str:
    resolved = Path(path).resolve()
    try:
        return str(resolved.relative_to(project.resolve()))
    except ValueError:
        return str(resolved)


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def print_summary(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def default_project_file(project: Path, relative: str) -> Path:
    return (project / relative).resolve()


def get_shots(document: dict[str, Any]) -> list[dict[str, Any]]:
    shots = document.get("shots")
    if not isinstance(shots, list):
        raise ValueError("JSON artifact must contain a top-level shots array")
    return [item for item in shots if isinstance(item, dict)]
