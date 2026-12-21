"""Local-only Phase 6 evaluation resources. No agent benchmark data is loaded."""

import json
import os
from contextlib import contextmanager
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace


@contextmanager
def isolated():
    from eval.experiment import fixtures
    from src.database.engine import get_engine

    folder = Path(__file__).resolve().parents[1] / ".local"
    folder.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        db = get_engine("sqlite:///" + (Path(tmp) / "phase6.db").as_posix())
        try:
            yield db, fixtures(db, SimpleNamespace(fixture="standard"))
        finally:
            db.dispose()


def offline():
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        RESOLVE_PROVIDER="offline",
        RESOLVE_INFERENCE="supervised",
        RESOLVE_TOOL_TRANSPORT="direct",
        RESOLVE_KNOWLEDGE_PROVIDER="synthetic",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    for k in list(os.environ):
        if k.startswith("TRUSTRAG_"):
            os.environ.pop(k)


def times(values):
    values = sorted(values)
    return {f"p{n}": round(values[ceil(len(values) * n / 100) - 1], 4) for n in (50, 95)}


def save(output, metrics, rows):
    path = Path(output).resolve()
    if not path.is_relative_to(Path(__file__).resolve().parents[1]) or path.suffix != ".json":
        raise ValueError("Choose a project-local JSON file")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8") as f:
        json.dump({"metrics": metrics, "rows": rows}, f, indent=2)
    print(json.dumps(metrics, indent=2))
